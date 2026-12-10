"""
Quantum Hardware Web Dashboard (Streamlit)

A browser-based companion to the desktop dashboard in `Final/dashboard.py`.
Reads/writes ONLY the local copy of the database inside this folder's own
`data/` directory — it never touches the original project files.

Run locally:
    streamlit run app.py
"""

import json
import os
import re
import textwrap
import time
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

from lib_data import (
    DataManager, PLATFORMS, PLATFORM_COLORS, PLATFORM_SHORT, PARAM_GROUPS,
    SCORE_WARN, extract_numeric, get_score, format_authors_short,
    ensure_dirs, PENDING_DIR, PROCESSED_DIR, UPLOAD_DIR, INSTRUCTIONS_PATH, DATA_DIR,
    ALGORITHMS, FLAG_INFO, SKILL_HARDWARE, SKILL_ALGO, deductions_text, first_number,
    algorithm_group,
    ALGO_INSTRUCTIONS_PATH, NO_ALGORITHM, ALGO_PLATFORMS, DATA_TYPES, ALGO_HW_COLS,
    ALGO_PHOTONIC_COLS, ALGO_NOISE_UNITS, is_empty, parse_plain, noise_value,
    runtime_hours, int_text, int_value, norm_title,
)
from write_to_db_web import write_paper
import importlib
import twin_shor as tw
import platform_compare as pc
# Streamlit Cloud keeps imported modules in memory between reruns, so after a GitHub
# upload an old twin_shor / platform_compare can stay loaded. Reload them every run so
# the site always uses the files that are in the repository.
tw = importlib.reload(tw)
pc = importlib.reload(pc)

# The site shows only the four hardware platforms — never "Generic" (user decision,
# 2026-12-06). Set here as well, so it holds even if the server keeps an older lib_data.
ALGO_PLATFORMS = list(PLATFORMS)

ensure_dirs()

st.set_page_config(
    page_title="Quantum Hardware Web Dashboard",
    page_icon="⚛️",
    layout="wide",
)

# ─── Data manager (fresh read each rerun — keeps all users in sync) ──────────

@st.cache_resource(ttl=2)
def get_dm():
    """Cached for 2 seconds only — long enough to avoid re-reading Excel on
    every widget interaction, short enough that uploads from any user show
    up for everyone almost immediately."""
    return DataManager()


def fmt_value(v, disp_unit):
    if disp_unit == 'µs' and v >= 1e6:
        return f"{v/1e6:.2f} s"
    if disp_unit == 'µs' and v >= 1000:
        return f"{v/1000:.2f} ms"
    if disp_unit == 'µs':
        return f"{v:.2f} µs"
    if disp_unit == '%':
        return f"{v:.3f}%"
    return f"{v:.3g}"


def parse_axis_label(text):
    m = re.match(r'(.+?)\s*\((.+?)\)$', text)
    if m:
        return m.group(1).strip(), m.group(2).strip()
    return text, None


def hex_to_rgba(hex_color, alpha=1.0):
    """Convert a #RRGGBB hex string to an rgba() string safe for Plotly."""
    try:
        h = hex_color.lstrip('#')
        r, g, b = int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
        return f"rgba({r},{g},{b},{alpha})"
    except Exception:
        return f"rgba(100,100,100,{alpha})"


def fit_ellipse_points(pts, n=60):
    """Return x,y boundary arrays of a covariance ellipse around pts (linear space)."""
    arr = np.array(pts)
    cx, cy = arr.mean(axis=0)
    if len(arr) >= 3:
        try:
            cov = np.cov(arr.T)
            vals, vecs = np.linalg.eigh(cov)
            order = vals.argsort()[::-1]
            vals, vecs = vals[order], vecs[:, order]
            a = 2.2 * np.sqrt(max(vals[0], 1e-12))
            b = 2.2 * np.sqrt(max(vals[1], 1e-12))
            theta = np.arctan2(vecs[1, 0], vecs[0, 0])
        except Exception:
            a = (arr[:, 0].ptp() or abs(cx) * 0.2 or 1) * 0.8
            b = (arr[:, 1].ptp() or abs(cy) * 0.2 or 1) * 0.8
            theta = 0
    else:
        a = (arr[:, 0].ptp() or abs(cx) * 0.2 or 1) * 0.8
        b = (arr[:, 1].ptp() or abs(cy) * 0.2 or 1) * 0.8
        theta = 0
    t = np.linspace(0, 2 * np.pi, n)
    ex = a * np.cos(t)
    ey = b * np.sin(t)
    x = cx + ex * np.cos(theta) - ey * np.sin(theta)
    y = cy + ex * np.sin(theta) + ey * np.cos(theta)
    return x, y, cx, cy


# ─── Reliability score explanations (shared by all pages) ────────────────────

def render_flag_legend():
    with st.expander("ℹ️ How reliability scores work"):
        st.markdown(
            "Every value starts at **10**. Points are deducted for each flag that applies. "
            "The numbers in parentheses after a value are "
            "`(F1, F2, F3, F4, total)`, so `97% (0,-3,0,-1,6)` means F2 and F4 "
            "were applied and the final score is 6."
        )
        st.table(pd.DataFrame(
            [{'Flag': code, 'Points': pts, 'Name': title, 'Applied when…': desc}
             for code, pts, title, desc in FLAG_INFO]
        ).set_index('Flag'))
        st.caption(f"Values scoring below {SCORE_WARN} are marked as low reliability. "
                   "Missing values are left empty: either the paper did not report them, "
                   "or no valid units or measurement protocol were given.")


def render_score_breakdown(row, cols, key):
    """Table of every scored value in one database row and what it was deducted for."""
    rows = []
    for c in cols:
        v = row.get(c)
        if not isinstance(v, str) or get_score(v) is None:
            continue
        rows.append({'Parameter': c, 'Value': v, 'Score': get_score(v),
                     'Deducted for': deductions_text(v)})
    if not rows:
        st.info("This row has no scored values.")
        return
    st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True, key=key)


# ─── Pages ────────────────────────────────────────────────────────────────────

def page_overview(dm: DataManager):
    st.header("📊 Database Overview")

    cards = dm.stat_cards()
    cols = st.columns(len(cards))
    for col, (k, v) in zip(cols, cards.items()):
        col.metric(k, v)
    st.caption("Counted across all databases — the four hardware databases and "
               "Algorithms & Noise. A paper stored in more than one row or database is "
               "counted once.")

    tabs = st.tabs(["Best Reported Values", "Database Table", "Reliability Score Breakdown",
                    "Parameter Glossary", "Contact Us"])
    with tabs[0]:
        st.subheader("Best Reported Values (by Platform)")
        best = dm.best_values_by_platform()
        for metric_label, plat_data in best.items():
            disp_unit = plat_data.get('disp_unit', '')
            entries = [(p, info) for p, info in plat_data.items() if p in PLATFORMS]
            if not entries:
                continue
            st.markdown(f"**{metric_label}**")
            cols = st.columns(len(entries))
            for col, (p, info) in zip(cols, entries):
                v = fmt_value(info['value'], disp_unit)
                col.markdown(
                    f"<div style='border:1.5px solid {PLATFORM_COLORS[p]}; border-radius:6px; "
                    f"padding:8px;'>"
                    f"<span style='color:{PLATFORM_COLORS[p]}; font-weight:bold; font-size:12px;'>"
                    f"{PLATFORM_SHORT[p]}</span><br>"
                    f"<span style='color:{PLATFORM_COLORS[p]}; font-weight:bold; font-size:20px;'>{v}</span><br>"
                    f"<span style='color:#777; font-size:11px;'>{info['year']}</span><br>"
                    f"<span style='font-size:11px;'>{info['paper']}</span>"
                    f"</div>", unsafe_allow_html=True)

    with tabs[1]:
        st.subheader("Database Table")
        plat_filter = st.selectbox("Platform", ['All'] + PLATFORMS, key='ov_platform')
        platforms = PLATFORMS if plat_filter == 'All' else [plat_filter]
        df = dm.combined(platforms)

        warns = dm.low_score_entries(None if plat_filter == 'All' else [plat_filter])
        if warns:
            with st.expander(f"⚠ {len(warns)} low-reliability-score entries (score < {SCORE_WARN})"):
                st.dataframe(pd.DataFrame(warns), use_container_width=True)

        if df.empty:
            st.info("No data for this selection.")
        else:
            display_cols = ['Platform', 'Paper Title', 'Research Group / Institution', 'Year',
                            'Single-Qubit Gate Fidelity', 'Two-Qubit Gate Fidelity', 'Readout Fidelity',
                            'T₁', 'T₂* (Ramsey)', 'Single-Qubit Gate Time', 'Two-Qubit Gate Time',
                            'Readout Time', 'Transport Time', 'URL']
            seen, ordered = set(), []
            for dc in display_cols:
                for c in df.columns:
                    if (dc == c or dc.lower() in c.lower()) and c not in seen:
                        ordered.append(c)
                        seen.add(c)

            st.dataframe(
                df[ordered],
                use_container_width=True,
                height=420,
                column_config={
                    "URL": st.column_config.LinkColumn("URL"),
                },
            )

    with tabs[2]:
        if df.empty:
            st.info("No data for this selection.")
        else:
            # ── Reliability score breakdown ──────────────────────────────────────────
            st.subheader("🔎 Reliability Score Breakdown")
            st.caption("Pick a paper to see each of its values, its score, and what points were "
                       "deducted for. The list follows the Platform filter in the Database "
                       "Table tab.")
            render_flag_legend()
            labels = [f"{PLATFORM_SHORT.get(r.get('Platform'), r.get('Platform'))} · "
                      f"{str(r.get('Paper Title', ''))[:110]}" for _, r in df.iterrows()]
            pick = st.selectbox("Paper", range(len(labels)), format_func=lambda i: labels[i],
                                key='ov_breakdown_paper')
            meta = {'Paper Title', 'Authors', 'Research Group / Institution', 'Journal', 'Year',
                    'URL', 'Platform'}
            row = df.iloc[pick]
            render_score_breakdown(row, [c for c in df.columns if c not in meta], key='ov_breakdown')

    with tabs[3]:
        # ── Parameter Glossary ────────────────────────────────────────────────────
        st.subheader("📖 Parameter Glossary")
        st.caption("Short explanations of every measured parameter in the database.")

        GLOSSARY = [
            ("T₁ — Energy Relaxation Time",
             "The characteristic time for a qubit to relax from its excited state (|1⟩) to its "
             "ground state (|0⟩) through energy exchange with the environment. "
             "It sets an upper bound on how long quantum information can be stored in the energy degree of freedom."),
            ("T₂* — Ramsey Coherence Time",
             "The coherence time measured using the Ramsey interferometry protocol, in which the "
             "qubit evolves freely between two π/2 pulses. "
             "It characterises the total dephasing rate, including contributions from both energy "
             "relaxation and low-frequency phase noise present during free evolution."),
            ("T₂ — Hahn Echo Coherence Time",
             "The coherence time measured using a spin-echo sequence, in which a refocusing π pulse "
             "is applied at the midpoint of free evolution. "
             "It characterises dephasing that remains after quasi-static, low-frequency noise has "
             "been refocused by the echo pulse."),
            ("T₂ — CPMG Coherence Time",
             "The coherence time measured using the Carr-Purcell-Meiboom-Gill (CPMG) protocol, "
             "which applies a periodic train of refocusing π pulses during free evolution. "
             "It characterises dephasing that remains after noise components within the pulse "
             "repetition bandwidth have been suppressed."),
            ("Single-Qubit Gate Fidelity",
             "A measure of how accurately a single-qubit unitary operation is implemented on the "
             "physical qubit, relative to the intended ideal operation. "
             "It is quantified as the overlap between the actual and ideal output states, "
             "averaged over a representative set of input states."),
            ("Two-Qubit Gate Fidelity",
             "A measure of how accurately a two-qubit unitary operation — typically an entangling "
             "gate — is implemented on the physical qubits, relative to the intended ideal operation. "
             "It is quantified as the overlap between the actual and ideal output states, "
             "averaged over a representative set of input states."),
            ("Readout Fidelity",
             "The probability of correctly identifying the quantum state of a qubit upon measurement. "
             "It accounts for both assignment errors (misidentifying |0⟩ as |1⟩ or vice versa) "
             "and, in some definitions, errors induced by the measurement process itself."),
            ("Single-Qubit Gate Time",
             "The duration of a single-qubit gate operation, defined as the time from the start "
             "to the end of the control pulse applied to the qubit. "
             "It is determined by the drive amplitude and the required rotation angle."),
            ("Two-Qubit Gate Time",
             "The duration of a two-qubit gate operation, defined as the time required to implement "
             "the entangling interaction between the two qubits. "
             "It depends on the coupling mechanism and the strength of the qubit–qubit interaction."),
            ("Readout Time",
             "The duration of the measurement operation applied to a qubit to determine its state. "
             "It encompasses the time required for the measurement signal to be acquired and "
             "processed to a binary outcome."),
            ("Transport Time",
             "The time required to physically relocate a qubit within the processor from one "
             "trapping or operational zone to another. "
             "It is relevant to architectures in which qubit connectivity is achieved through "
             "physical movement rather than fixed coupling."),
        ]

        for param_name, explanation in GLOSSARY:
            with st.expander(param_name):
                st.write(explanation)

    with tabs[4]:
        # ── Contact Us ────────────────────────────────────────────────────────────
        st.subheader("✉️ Contact Us")
        st.markdown(
            "Found an error in the database, have a suggestion, or want to contribute a paper? "
            "We'd love to hear from you."
        )
        st.markdown(
            "<div style='background:#f0f4ff; border:1.5px solid #90aee8; border-radius:8px; "
            "padding:14px 20px; display:inline-block; font-size:16px;'>"
            "📧 <a href='mailto:romi283@gmail.com' style='color:#1a56db; text-decoration:none;'>"
            "romi283@gmail.com</a>"
            "</div>",
            unsafe_allow_html=True,
        )


def page_explorer(dm: DataManager):
    st.header("🔍 Parameter Explorer")

    c1, c2, c3 = st.columns(3)
    platform = c1.selectbox("Platform", PLATFORMS, key='exp_platform')
    df = dm.dfs.get(platform, pd.DataFrame())
    cols = dm.param_cols(platform)
    if not cols:
        st.info("No parameter columns for this platform.")
        return
    param = c2.selectbox("Parameter", cols, key='exp_param')
    view = c3.selectbox("View As", ['Table', 'Bar Chart', 'Box Plot'], key='exp_view')

    explanations = {
        'Table': "Shows each paper with a value for this parameter. Papers without data "
                 "for this parameter are excluded.",
        'Bar Chart': "Each bar = one paper's value. Hover a bar to see the full paper title.",
        'Box Plot': "Shows the statistical distribution: box = middle 50% (IQR), "
                    "line = median, whiskers = data range.",
    }
    st.caption(explanations.get(view, ''))

    if df.empty or not param:
        st.info("No data.")
        return
    col = dm.match_col(df, param)
    if not col:
        st.info("No data.")
        return

    unit = 'µs'
    for group, params in PARAM_GROUPS.items():
        if any(k.lower() in param.lower() for k in params):
            for k, (u, _) in params.items():
                if k.lower() in param.lower():
                    unit = u
                    break

    if view == 'Table':
        meta = ['Paper Title', 'Research Group / Institution', 'Year', 'URL']
        disp_cols = [c for c in meta if c in df.columns] + [col]
        mask = df[col].apply(lambda v: isinstance(v, str) and v.strip() != '')
        sub = df.loc[mask, disp_cols]
        st.dataframe(
            sub, use_container_width=True, height=420,
            column_config={"URL": st.column_config.LinkColumn("URL")},
        )
        return

    vals, labels = [], []
    for _, row in df.iterrows():
        v = extract_numeric(row.get(col), as_unit=unit)
        if v is not None:
            vals.append(v)
            labels.append(str(row.get('Paper Title', '')) or 'Untitled')

    if not vals:
        st.info("No numeric data for this parameter.")
        return

    color = PLATFORM_COLORS.get(platform, '#1565C0')

    if view == 'Bar Chart':
        # Short numeric x-axis labels; full paper title + value shown on hover only.
        idx = list(range(1, len(vals) + 1))
        fig = go.Figure(go.Bar(
            x=idx, y=vals, marker_color=color,
            marker_line_color='black', marker_line_width=0.7,
            customdata=labels,
            hovertemplate="<b>%{customdata}</b><br>Value: %{y:.4g} " + unit + "<extra></extra>",
        ))
        fig.update_xaxes(title="Paper # (hover a bar for full title)", dtick=1)
        fig.update_yaxes(title=f"{param} ({unit})")
        fig.update_layout(title=f"{platform} — {param}", height=520)
        st.plotly_chart(fig, use_container_width=True)
    else:  # Box Plot
        fig = go.Figure(go.Box(
            y=vals, name=param, marker_color=color, boxmean=True,
        ))
        fig.update_yaxes(title=f"{param} ({unit})")
        fig.update_layout(title=f"{platform} — {param}", height=520)
        st.plotly_chart(fig, use_container_width=True)


def page_comparison(dm: DataManager):
    st.header("⚖️ Technology Comparison")

    c1, c2, c3 = st.columns([2, 2, 1])
    all_params = [p for group in PARAM_GROUPS.values() for p in group]
    param = c1.selectbox("Parameter", all_params, key='cmp_param')
    chart_type = c2.selectbox("Chart Type", ['Box Plot', 'Scatter (by paper)', 'Bar (mean ± std)'],
                              key='cmp_chart')
    log_y = c3.checkbox("Log Y", value=True, key='cmp_log')

    platforms = st.multiselect("Platforms", PLATFORMS, default=PLATFORMS, key='cmp_platforms')
    if not platforms:
        st.info("Select at least one platform.")
        return

    unit = 'µs'
    for group, params in PARAM_GROUPS.items():
        if param in params:
            unit, _ = params[param]
            break

    data = dm.get_param_values(platforms, param, unit)
    active = [(p, data[p]) for p in platforms if data.get(p)]
    if not active:
        st.info("No data for this selection.")
        return

    fig = go.Figure()
    if chart_type == 'Box Plot':
        for p, vals in active:
            fig.add_trace(go.Box(y=vals, name=PLATFORM_SHORT[p], marker_color=PLATFORM_COLORS[p]))
    elif chart_type == 'Scatter (by paper)':
        for p, vals in active:
            fig.add_trace(go.Scatter(
                x=[PLATFORM_SHORT[p]] * len(vals), y=vals, mode='markers',
                marker=dict(color=PLATFORM_COLORS[p], size=10, line=dict(color='black', width=0.7)),
                name=PLATFORM_SHORT[p]))
    else:  # Bar (mean ± std)
        means = [np.mean(v) for _, v in active]
        stds = [np.std(v) for _, v in active]
        labels = [PLATFORM_SHORT[p] for p, _ in active]
        colors = [PLATFORM_COLORS[p] for p, _ in active]
        fig.add_trace(go.Bar(x=labels, y=means, error_y=dict(type='data', array=stds),
                             marker_color=colors, marker_line_color='black', marker_line_width=0.7))

    if log_y:
        fig.update_yaxes(type='log')
    fig.update_yaxes(title=f"{param} ({unit})", gridcolor='#DDDDDD', griddash='dash')
    fig.update_xaxes(gridcolor='#DDDDDD', griddash='dash')
    fig.update_layout(title=f"{param} by Platform", height=560, plot_bgcolor='#F9F9F9')
    st.plotly_chart(fig, use_container_width=True)


def page_roadmap(dm: DataManager):
    st.header("📈 Roadmap Over Time")

    c1, c2, c3 = st.columns([2, 2, 1])
    all_params = [p for group in PARAM_GROUPS.values() for p in group]
    param = c1.selectbox("Parameter", all_params, key='rm_param')
    platforms = c2.multiselect("Platforms", PLATFORMS, default=PLATFORMS, key='rm_platforms')
    log_y = c3.checkbox("Log Y", value=True, key='rm_log')
    trend = st.checkbox("Show trend line per platform", value=True, key='rm_trend')

    if not platforms:
        st.info("Select at least one platform.")
        return

    unit = 'µs'
    for group, params in PARAM_GROUPS.items():
        if param in params:
            unit, _ = params[param]
            break

    rows = dm.get_timeseries(platforms, param, unit)
    if not rows:
        st.info("No data for this selection.")
        return

    fig = go.Figure()
    by_plat = {}
    for r in rows:
        by_plat.setdefault(r['platform'], []).append(r)

    for p, pts in by_plat.items():
        pts.sort(key=lambda r: r['year'])
        xs = [r['year'] for r in pts]
        ys = [r['value'] for r in pts]
        hover_text = [
            f"{format_authors_short(r['authors'])}, {r['journal']}, {r['year']}"
            if r['journal'] else f"{format_authors_short(r['authors'])}, {r['year']}"
            for r in pts
        ]
        fig.add_trace(go.Scatter(
            x=xs, y=ys, mode='markers', name=PLATFORM_SHORT[p],
            marker=dict(color=PLATFORM_COLORS[p], size=11, line=dict(color='black', width=0.7)),
            customdata=hover_text,
            hovertemplate="%{customdata}<br>Value: %{y:.4g} " + unit + "<extra></extra>",
        ))
        if trend and len(pts) >= 2:
            try:
                log_vals = np.log10(ys) if log_y else np.array(ys)
                z = np.polyfit(xs, log_vals, 1)
                px_ = np.linspace(min(xs), max(xs), 50)
                py = np.poly1d(z)(px_)
                if log_y:
                    py = 10 ** py
                fig.add_trace(go.Scatter(
                    x=px_, y=py, mode='lines', line=dict(color=PLATFORM_COLORS[p], dash='dash'),
                    showlegend=False, hoverinfo='skip'))
            except Exception:
                pass

    if log_y:
        fig.update_yaxes(type='log')
    fig.update_xaxes(title='Year', gridcolor='#DDDDDD', griddash='dash')
    fig.update_yaxes(title=f"{param} ({unit})", gridcolor='#DDDDDD', griddash='dash')
    fig.update_layout(title=f"{param} over Time", height=580, plot_bgcolor='#F9F9F9')
    st.plotly_chart(fig, use_container_width=True)
    st.caption("Hover a point to see: First Author … Last Author, Journal, Year")


def page_tradeoff(dm: DataManager):
    st.header("🔀 Trade-off / Benchmark")
    st.caption("Square = Single-Qubit pair · Triangle = Two-Qubit pair · Circle = Mixed parameters. "
              "Ellipses show each platform's cluster.")

    x_options = ['Single-Qubit Gate Time (µs)', 'Two-Qubit Gate Time (µs)', 'Readout Time (µs)',
                'T₁ (µs)', 'T₂* (Ramsey) (µs)', 'T₂ (Hahn Echo) (µs)']
    y_options = ['Single-Qubit Gate Fidelity (%)', 'Two-Qubit Gate Fidelity (%)',
                'Readout Fidelity (%)', 'T₂ (Hahn Echo) (µs)', 'T₁ (µs)']

    c1, c2 = st.columns(2)
    x_label = c1.selectbox("X Axis", x_options, key='tb_x')
    y_label = c2.selectbox("Y Axis", y_options, key='tb_y')

    preset = st.radio("Quick preset", ['(custom)', '2Q Fidelity vs Gate Time',
                                       '1Q Fidelity vs Gate Time', 'Readout F vs Readout Time'],
                      horizontal=True, key='tb_preset')
    presets = {
        '2Q Fidelity vs Gate Time': ('Two-Qubit Gate Time (µs)', 'Two-Qubit Gate Fidelity (%)'),
        '1Q Fidelity vs Gate Time': ('Single-Qubit Gate Time (µs)', 'Single-Qubit Gate Fidelity (%)'),
        'Readout F vs Readout Time': ('Readout Time (µs)', 'Readout Fidelity (%)'),
    }
    if preset in presets:
        x_label, y_label = presets[preset]

    platforms = st.multiselect("Platforms", PLATFORMS, default=PLATFORMS, key='tb_platforms')
    if not platforms:
        st.info("Select at least one platform.")
        return

    xcol, xunit = parse_axis_label(x_label)
    ycol, yunit = parse_axis_label(y_label)
    rows = dm.get_scatter_xy(platforms, xcol, ycol, xunit or 'µs', yunit or '%')
    if not rows:
        st.info("No data for this selection.")
        return

    combo = (xcol + ' ' + ycol).lower()
    if 'two-qubit' in combo:
        marker_symbol, marker_name = 'triangle-up', 'Two-Qubit pair'
    elif 'single-qubit' in combo:
        marker_symbol, marker_name = 'square', 'Single-Qubit pair'
    else:
        marker_symbol, marker_name = 'circle', 'Mixed parameters'

    by_plat = {}
    for r in rows:
        by_plat.setdefault(r['platform'], []).append(r)

    fig = go.Figure()
    # Ellipses first (behind points)
    for p, pts in by_plat.items():
        if len(pts) < 2:
            continue
        color = PLATFORM_COLORS.get(p, '#888888')
        xy = [(r['x'], r['y']) for r in pts]
        ex, ey, cx, cy = fit_ellipse_points(xy)
        fig.add_trace(go.Scatter(
            x=ex, y=ey, mode='lines', fill='toself',
            fillcolor=hex_to_rgba(color, 0.13),
            line=dict(color=hex_to_rgba(color, 1.0), width=1.4),
            showlegend=False, hoverinfo='skip'))
        fig.add_annotation(x=cx, y=cy, text=f"<b>{PLATFORM_SHORT.get(p, p)}</b>",
                           showarrow=False, font=dict(color=color, size=11),
                           yshift=25)

    for p, pts in by_plat.items():
        color = PLATFORM_COLORS.get(p, '#888888')
        fig.add_trace(go.Scatter(
            x=[r['x'] for r in pts], y=[r['y'] for r in pts], mode='markers',
            marker=dict(symbol=marker_symbol, color=hex_to_rgba(color, 1.0), size=13,
                       line=dict(color='black', width=1)),
            name=PLATFORM_SHORT.get(p, p),
            customdata=[r['paper'] for r in pts],
            hovertemplate="<b>%{customdata}</b><br>x=%{x:.4g}, y=%{y:.4g}<extra></extra>",
        ))

    fig.update_xaxes(title=x_label, gridcolor='#DDDDDD', griddash='dash')
    fig.update_yaxes(title=y_label, gridcolor='#DDDDDD', griddash='dash')
    fig.update_layout(title=f"{ycol} vs {xcol} — {marker_name}", height=620, plot_bgcolor='#F9F9F9')
    st.plotly_chart(fig, use_container_width=True)


# ─── Algorithms & Noise (second skill, ALGONOISE) ────────────────────────────

ALGO_SYMBOLS = {'Shor': 'diamond', 'QAOA': 'circle', 'VQE': 'square', 'Grover': 'triangle-up',
                'QPE': 'star', NO_ALGORITHM: 'x'}
ALGO_GROUPS = ALGORITHMS + [NO_ALGORITHM]
GENERIC_COLOR = '#757575'
PROBLEM_SIZE_UNIT = {'Shor': 'bits', 'QAOA': 'nodes', 'QPE': 'bits', 'Grover': 'qubits',
                     'VQE': 'qubits'}
DEVICE_QUBITS_LABEL = 'Device Qubits (Experimental)'
PROBLEM_SIZE_MEANING = {
    'Shor': 'number of bits of the integer factored',
    'QPE': 'bits of precision of the estimated phase',
    'QAOA': 'number of nodes of the problem graph',
    'Grover': 'qubits in the search register (n qubits = 2ⁿ entries)',
    'VQE': 'number of qubits the Hamiltonian is encoded in',
}


def _plat_color(p):
    return PLATFORM_COLORS.get(p, GENERIC_COLOR)


def _plat_short(p):
    return PLATFORM_SHORT.get(p, p)


def _join_unique(values):
    out = []
    for v in values:
        s = '' if is_empty(v) else str(v)
        if s and s not in out:
            out.append(s)
    return ', '.join(out)


def _papers_table(sub):
    """One row per paper (rows with the same title are merged)."""
    rows = []
    for _, g in sub.groupby('Paper Key', sort=False):
        first = g.iloc[0]
        qc = [int_value(v) for v in g.get('Physical Qubit Count', pd.Series(dtype=object))]
        qc = [q for q in qc if q is not None]
        rows.append({
            'Platform': _join_unique(g['Platform']),
            'Data Type': _join_unique(g['Data Type']),
            'Algorithms': _join_unique(g['Algorithm']) or '—',
            DEVICE_QUBITS_LABEL: int(max(qc)) if qc else None,
            'Also in hardware DB': _join_unique(g['Hardware DB']),
            'Year': first.get('Year'),
            'Paper Title': first.get('Paper Title'),
            'Authors': first.get('Authors') if not is_empty(first.get('Authors')) else '',
            'Journal': _join_unique(g['Journal']),
            'URL': _join_unique(g['URL']),
            '# Rows': len(g),
        })
    return pd.DataFrame(rows)


# ─── Hover text and axis formatting shared by every chart on this page ───────

def _wrap(text, width=80):
    return "<br>".join(textwrap.wrap(str(text), width)) if text else ''


def authors_hover(authors, n=3):
    """Authors of one paper for a tooltip: up to n names, then 'et al. (N authors)'.
    The full list stays in Paper Details. Nothing is invented when it is missing."""
    if is_empty(authors):
        return "Authors: not recorded"
    s = str(authors).replace(' and ', ', ').replace(';', ',')
    parts = [p.strip() for p in s.split(',') if p.strip()]
    if len(parts) <= n + 1:
        text = ', '.join(parts)
    else:
        text = f"{', '.join(parts[:n])} et al. ({len(parts)} authors)"
    return _wrap("Authors: " + text)


def paper_hover(title, authors, extra=''):
    return f"<b>{_wrap(title)}</b><br>{authors_hover(authors)}" + (f"<br>{extra}" if extra else '')


_SUPERSCRIPT = str.maketrans('-0123456789', '⁻⁰¹²³⁴⁵⁶⁷⁸⁹')


def _pow10_text(k):
    """Label of the tick at 10^k: 1 … 1,000,000 written out, otherwise 10ⁿ."""
    if 0 <= k <= 6:
        return f"{10 ** k:,}"
    if -3 <= k < 0:
        return f"{10.0 ** k:g}"
    return "10" + str(k).translate(_SUPERSCRIPT)


def _positive(values):
    return [v for v in values if v is not None and np.isfinite(v) and v > 0]


def log_axis(fig, axis, values, title):
    """Log axis labelled only at powers of ten; the 2…9 positions between them are
    drawn as unlabelled minor gridlines. Tick positions are the true values."""
    vals = _positive(values)
    upd = dict(title=title, type='log', gridcolor='#DDDDDD', griddash='dash')
    if vals:
        lo = int(np.floor(np.log10(min(vals))))
        hi = int(np.ceil(np.log10(max(vals))))
        if hi == lo:
            hi += 1
        ks = list(range(lo, hi + 1))
        upd.update(tickmode='array', tickvals=[10.0 ** k for k in ks],
                   ticktext=[_pow10_text(k) for k in ks], range=[lo - 0.2, hi + 0.2],
                   minor=dict(tickmode='array',
                              tickvals=[m * 10.0 ** k for k in ks[:-1] for m in range(2, 10)],
                              showgrid=True, gridcolor='#EEEEEE', ticks=''))
    (fig.update_xaxes if axis == 'x' else fig.update_yaxes)(**upd)


# Runtime is drawn in hours; ticks sit at readable time units (true positions).
RUNTIME_TICKS = [(1 / 3.6e9, '1 µs'), (1 / 3.6e6, '1 ms'), (1 / 3600, '1 s'), (1 / 60, '1 min'),
                 (1.0, '1 hour'), (24.0, '1 day'), (24.0 * 30, '30 days'),
                 (8766.0, '1 year'), (87660.0, '10 years'), (876600.0, '100 years')]


def runtime_axis(fig, axis, values, title='Runtime'):
    vals = _positive(values)
    upd = dict(title=f"{title} (log scale)", type='log', gridcolor='#DDDDDD', griddash='dash')
    if vals:
        lo, hi = min(vals), max(vals)
        below = [t for t in RUNTIME_TICKS if t[0] <= lo]
        above = [t for t in RUNTIME_TICKS if t[0] >= hi]
        start = RUNTIME_TICKS.index(below[-1]) if below else 0
        end = RUNTIME_TICKS.index(above[0]) if above else len(RUNTIME_TICKS) - 1
        ticks = RUNTIME_TICKS[start:end + 1]
        upd.update(tickmode='array', tickvals=[t[0] for t in ticks],
                   ticktext=[t[1] for t in ticks],
                   range=[np.log10(min(lo, ticks[0][0])) - 0.2,
                          np.log10(max(hi, ticks[-1][0])) + 0.2])
    (fig.update_xaxes if axis == 'x' else fig.update_yaxes)(**upd)


def year_axis(fig, axis, years):
    """Publication years as whole numbers only."""
    ys = [int(y) for y in years if y is not None]
    upd = dict(title='Year', gridcolor='#DDDDDD', griddash='dash', tickformat='d')
    if ys:
        span = max(ys) - min(ys)
        step = 1 if span <= 12 else 2 if span <= 24 else 5
        upd.update(tickmode='linear', tick0=min(ys) - min(ys) % step, dtick=step,
                   range=[min(ys) - 0.7, max(ys) + 0.7])
    (fig.update_xaxes if axis == 'x' else fig.update_yaxes)(**upd)


def linear_axis(fig, axis, title, suffix=''):
    (fig.update_xaxes if axis == 'x' else fig.update_yaxes)(
        title=title, type='linear', gridcolor='#DDDDDD', griddash='dash',
        exponentformat='none', separatethousands=True, ticksuffix=suffix)


ALGO_CHAR = {'Shor': '◆', 'QAOA': '●', 'VQE': '■', 'Grover': '▲', 'QPE': '★',
             NO_ALGORITHM: '✖'}


def chart_legend(platforms, algorithms, kinds):
    """Legend as one block of text under a chart: it takes its own space and can never
    cover the data, at any screen width."""
    def item(sym, label, color='#555'):
        return (f"<span style='white-space:nowrap; margin-right:14px;'>"
                f"<span style='color:{color}; font-size:16px;'>{sym}</span> {label}</span>")
    parts = []
    if platforms:
        parts.append("<b>Color:</b> " + "".join(item(c, n, col) for n, col, c in platforms))
    if algorithms:
        parts.append("<b>Shape:</b> " + "".join(item(c, n) for n, c in algorithms))
    fills = []
    if True in kinds:
        fills.append(item('●', 'filled = run on a real device'))
    if False in kinds:
        fills.append(item('○', 'hollow = theoretical estimate / simulation'))
    if fills:
        parts.append("<b>Fill:</b> " + "".join(fills))
    return ("<div style='font-size:13px; line-height:1.9; margin-top:-8px;'>"
            + "<br>".join(parts) + "</div>")


def log_toggle(key, label="Logarithmic Y axis"):
    """Axes are linear by default; the reader can switch one to a log scale."""
    return st.checkbox(label, value=False, key=key,
                       help="Off (default): linear axis. On: logarithmic axis — useful only "
                            "when the values span several orders of magnitude.")


def page_algorithms(dm: DataManager):
    st.header("🧮 Algorithms & Noise")
    st.caption("Published papers that run or analyse one of five quantum algorithms — "
               "Shor, QAOA, VQE, Grover and QPE. For each paper: how large a problem was "
               "solved (or analysed), what resources it needed, and the noise of the "
               "hardware it used or assumed. All values are taken from the paper's text only.")
    render_flag_legend()
    with st.expander("ℹ️ What this page shows and what the terms mean"):
        st.markdown(
            "**Data Type**\n"
            "- **Experimental** — the algorithm was run on a real quantum device.\n"
            "- **Theoretical estimate** — the paper calculates the resources the algorithm "
            "would need, usually on a future error-corrected computer.\n"
            "- **Simulation** — the algorithm was run on a classical computer, using a model "
            "of the quantum hardware.\n\n"
            "**Problem Size** — the size of the problem the algorithm solves, in the standard "
            "measure for that algorithm (below). It describes the problem, not the device. "
            "When a paper reports several sizes, the largest is recorded.\n\n"
            "| Algorithm | Task | Problem Size measured as |\n|---|---|---|\n"
            "| Shor | Factor an integer *N* | bits of *N* (e.g. RSA-2048 → 2048 bits) |\n"
            "| QPE | Estimate an eigenvalue phase of a unitary | bits of precision of the "
            "phase (qubits in the measurement register) |\n"
            "| QAOA | Approximately solve an optimisation problem on a graph (e.g. MaxCut) "
            "| nodes of the graph |\n"
            "| Grover | Search an unstructured database | qubits in the search register "
            "(*n* qubits = 2ⁿ entries) |\n"
            "| VQE | Estimate the ground-state energy of a Hamiltonian (e.g. a molecule) "
            "| qubits the Hamiltonian is encoded in |\n\n"
            f"**{DEVICE_QUBITS_LABEL}** — physical qubits of the quantum device used in the "
            "experiment, as stated in the paper (photons on photonic devices).\n\n"
            "**Logical / Physical Qubits Required** — the paper's calculated requirement: "
            "logical = error-corrected qubits; physical = hardware qubits including the "
            "error-correction overhead.\n\n"
            "**Runtime** — time to complete the computation, as stated in the paper.\n\n"
            "**Hardware & noise** — coherence times (T₁, T₂), gate and readout fidelities "
            "and durations. With a reliability score: measured in the paper. Without a score: "
            "assumed by a theoretical or simulation paper.\n\n"
            "Counts are of papers: a paper that covers two algorithms is one paper with two "
            "entries."
        )

    df = dm.algo_merged()
    if df.empty or 'Algorithm' not in df.columns:
        st.info("No papers in the Algorithms & Noise database yet.")
        return
    df['Algorithm Group'] = df['Algorithm'].apply(algorithm_group)
    df['Data Type'] = df['Data Type'].fillna('')
    df['Experimental'] = df['Data Type'] == 'Experimental'
    df = df[df['Platform'].isin(ALGO_PLATFORMS)]  # four hardware platforms only

    # ── Filters (apply to every tab) ─────────────────────────────────────────
    f1, f2, f3 = st.columns(3)
    algos = f1.multiselect("Algorithms", ALGO_GROUPS, default=ALGO_GROUPS, key='al_algos')
    plats = f2.multiselect("Platforms", ALGO_PLATFORMS, default=ALGO_PLATFORMS, key='al_plats')
    types = f3.multiselect("Data type", DATA_TYPES, default=DATA_TYPES, key='al_types')
    sub = df[df['Algorithm Group'].isin(algos) & df['Platform'].isin(plats)
             & df['Data Type'].isin(types)]
    if sub.empty:
        st.info("No entries for this selection.")
        return

    c = st.columns(4)
    c[0].metric("# Papers", sub['Paper Key'].nunique())
    c[1].metric("# Algorithm Entries", int((sub['Algorithm Group'] != NO_ALGORITHM).sum()))
    c[2].metric("Experimental Papers", sub.loc[sub['Experimental'], 'Paper Key'].nunique())
    c[3].metric("Also in a Hardware DB", sub.loc[sub['Hardware DB'] != '', 'Paper Key'].nunique())

    # ── Scatter helper: color = platform, shape = algorithm, filled = experimental
    def scatter(fig, data, xy_fn, hover_fn, log_x=False, log_y=False):
        """Adds the points; returns (number drawn, number left out because a value
        is zero or negative on a log axis)."""
        n = dropped = 0
        seen_plats, seen_groups, seen_kinds = set(), set(), set()
        for p in ALGO_PLATFORMS:
            for g in ALGO_GROUPS:
                for experimental in (True, False):
                    pts = data[(data['Platform'] == p) & (data['Algorithm Group'] == g)
                               & (data['Experimental'] == experimental)]
                    xs, ys, hover = [], [], []
                    for _, r in pts.iterrows():
                        xy = xy_fn(r)
                        if xy is None or None in xy:
                            continue
                        if (log_x and xy[0] <= 0) or (log_y and xy[1] <= 0):
                            dropped += 1
                            continue
                        xs.append(xy[0])
                        ys.append(xy[1])
                        hover.append(hover_fn(r))
                    if not xs:
                        continue
                    n += len(xs)
                    color = hex_to_rgba(_plat_color(p), 1.0)
                    seen_plats.add(p)
                    seen_groups.add(g)
                    seen_kinds.add(experimental)
                    fig.add_trace(go.Scatter(
                        x=xs, y=ys, mode='markers', showlegend=False,
                        name=f"{_plat_short(p)} · {g}" + ("" if experimental else " (theory/sim)"),
                        marker=dict(symbol=ALGO_SYMBOLS[g] + ("" if experimental else "-open"),
                                    color=color, size=10,
                                    line=dict(color='black' if experimental else color,
                                              width=1.5)),
                        customdata=hover,
                        hovertemplate="%{customdata}<extra></extra>"))
        # Legend drawn as text under the chart (see show()), so it never covers data.
        legend_html['html'] = chart_legend(
            [(_plat_short(p), _plat_color(p), '●') for p in ALGO_PLATFORMS if p in seen_plats],
            [(g, ALGO_CHAR[g]) for g in ALGO_GROUPS if g in seen_groups],
            seen_kinds)
        return n, dropped

    def base_hover(r):
        return paper_hover(
            r.get('Paper Title', ''), r.get('Authors'),
            f"{r.get('Algorithm') if not is_empty(r.get('Algorithm')) else '—'} · "
            f"{r.get('Data Type', '')} · {_plat_short(r.get('Platform'))} · "
            f"{int_text(r.get('Year'))}")

    legend_html = {'html': ''}

    def show(fig, dropped=0):
        fig.update_layout(height=520, plot_bgcolor='#F9F9F9', margin=dict(t=20, r=20),
                          showlegend=False)
        st.plotly_chart(fig, use_container_width=True)
        st.markdown(legend_html['html'], unsafe_allow_html=True)
        if dropped:
            st.caption(f"{dropped} entr{'y' if dropped == 1 else 'ies'} with a zero or negative "
                       "value cannot be drawn on a logarithmic axis and are not shown.")

    def xs_of(data, fn):
        return [v for v in (fn(r) for _, r in data.iterrows()) if v is not None]

    legend_note = ''  # the legend under each chart explains color, shape and fill

    tabs = st.tabs(["Coverage", "Papers", "Paper Details", "Resource Estimates",
                    "Device Size", "Problem Size", "Hardware & Noise"])

    # ── Coverage matrix ──────────────────────────────────────────────────────
    with tabs[0]:
        st.subheader("Coverage: Algorithm × Platform")
        approved = sub[sub['Algorithm Group'] != NO_ALGORITHM]
        cov = approved.drop_duplicates(['Paper Key', 'Algorithm Group', 'Platform'])
        rows_shown = [a for a in ALGORITHMS if a in algos]
        matrix = pd.crosstab(cov['Algorithm Group'], cov['Platform']).reindex(
            index=rows_shown, columns=ALGO_PLATFORMS, fill_value=0)
        titles = [["<br>".join(
            "• " + textwrap.shorten(str(t), 80)
            for t in cov[(cov['Algorithm Group'] == a) & (cov['Platform'] == p)]['Paper Title'])
            or 'No papers' for p in ALGO_PLATFORMS] for a in rows_shown]
        if rows_shown:
            fig = go.Figure(go.Heatmap(
                z=matrix.values, x=[_plat_short(p) for p in ALGO_PLATFORMS], y=rows_shown,
                text=matrix.values, texttemplate="%{text}", colorscale='Blues', showscale=False,
                customdata=titles,
                hovertemplate="<b>%{y} on %{x}: %{z} paper(s)</b><br>%{customdata}<extra></extra>"))
            fig.update_yaxes(autorange='reversed')
            fig.update_layout(height=340, margin=dict(t=20, b=20))
            st.plotly_chart(fig, use_container_width=True)
            st.caption("Number of papers for each algorithm on each platform. A paper that covers "
                       "two algorithms is counted in both rows. An empty cell means no such paper "
                       "is in the database yet. Hover a cell to see its papers.")
        none = sub[sub['Algorithm Group'] == NO_ALGORITHM].drop_duplicates('Paper Key')
        if not none.empty:
            st.markdown(f"**Papers without an approved algorithm ({len(none)})**")
            st.caption("These papers are in the database for their hardware data; the algorithm "
                       "they run is not one of the five above.")
            st.dataframe(none[['Paper Title', 'Authors', 'Year', 'Platform', 'Data Type']],
                         use_container_width=True, hide_index=True, key='al_no_algo')

    # ── Papers table (one row per paper) ─────────────────────────────────────
    papers = _papers_table(sub)
    with tabs[1]:
        st.subheader("Papers")
        st.dataframe(papers, use_container_width=True, height=440, hide_index=True,
                     column_config={"URL": st.column_config.LinkColumn("URL"),
                                    DEVICE_QUBITS_LABEL: st.column_config.NumberColumn(
                                        format="%d",
                                        help="Qubits of the real device in the experiment, as "
                                             "reported (not the problem size)")})

    # ── Paper details (all rows of one paper, merged) ────────────────────────
    with tabs[2]:
        st.subheader("🔎 Paper Details")
        st.caption("All data recorded for one paper.")
        titles = [str(t) for t in papers['Paper Title']]
        pick = st.selectbox("Paper", titles, key='al_detail_paper')
        key = sub[sub['Paper Title'].astype(str) == pick]['Paper Key'].iloc[0]
        rows = sub[sub['Paper Key'] == key]
        first = rows.iloc[0]
        meta_cols = st.columns(4)
        meta_cols[0].markdown(f"**Year**  \n{int_text(first.get('Year')) or '—'}")
        meta_cols[1].markdown(f"**Platform**  \n{_join_unique(rows['Platform'])}")
        meta_cols[2].markdown(f"**Journal**  \n{_join_unique(rows['Journal']) or '—'}")
        hw_db = _join_unique(rows['Hardware DB'])
        meta_cols[3].markdown(f"**Also in hardware DB**  \n{(hw_db + '.xlsx') if hw_db else 'No'}")
        st.markdown(f"**Authors:** {first.get('Authors', '') if not is_empty(first.get('Authors')) else '—'}  \n"
                    f"**Institution:** {first.get('Research Group / Institution', '') if not is_empty(first.get('Research Group / Institution')) else '—'}")
        url = _join_unique(rows['URL'])
        if url:
            st.markdown(f"**URL:** {url}")

        st.markdown("**Algorithm resources**")
        res = []
        for _, r in rows.iterrows():
            res.append({'Data Type': r.get('Data Type'),
                        'Algorithm': r.get('Algorithm') if not is_empty(r.get('Algorithm')) else '—',
                        'Problem Size': r.get('Problem Size') if not is_empty(r.get('Problem Size')) else '',
                        DEVICE_QUBITS_LABEL: int_text(r.get('Physical Qubit Count')),
                        'Logical Qubits Required': int_text(r.get('Logical Qubits Required')),
                        'Physical Qubits Required': int_text(r.get('Physical Qubits Required')),
                        'Runtime': r.get('Runtime') if not is_empty(r.get('Runtime')) else ''})
        st.dataframe(pd.DataFrame(res), use_container_width=True, hide_index=True,
                     key='al_detail_res')
        st.caption(f"Problem Size = size of the problem solved. {DEVICE_QUBITS_LABEL} = qubits "
                   "of the device used. Qubits Required = the paper's calculated requirement.")

        st.markdown("**Hardware & noise**")
        noise_rows, seen = [], set()
        for _, r in rows.iterrows():
            srcs = r.get('Value Source') or {}
            dt = r.get('Data Type')
            for col in ALGO_HW_COLS + ALGO_PHOTONIC_COLS:
                v = r.get(col)
                if is_empty(v) or (dt, col, str(v)) in seen:
                    continue
                seen.add((dt, col, str(v)))
                sc = get_score(str(v))
                if col in srcs:
                    origin = "Measured in this paper (Experimental) — linked by paper title"
                elif dt == 'Experimental':
                    origin = ("Measured in this paper (Experimental)" if sc is not None
                              else "Reported in this paper (Experimental), not scored")
                elif dt == 'Theoretical estimate':
                    origin = "Assumed input of this paper's theoretical estimate"
                elif dt == 'Simulation':
                    origin = "Assumed input of this paper's simulation"
                else:
                    origin = "Not recorded"
                noise_rows.append({
                    'Parameter': col, 'Value (unit, score)': str(v),
                    'Unit shown in charts': ALGO_NOISE_UNITS.get(col, ''),
                    'Origin': origin, 'Score': sc,
                    'Deducted for': deductions_text(str(v)),
                    'Stored in': srcs.get(col, 'Algorithms & Noise.xlsx').replace('linked from ', ''),
                })
        if noise_rows:
            st.dataframe(pd.DataFrame(noise_rows), use_container_width=True, hide_index=True,
                         key='al_detail_noise')
            st.caption("Origin: measured in this paper, or assumed as an input by a theoretical "
                       "estimate or simulation. Different parameters may come from different "
                       "measurements in the paper.")
        else:
            st.info("No hardware or noise values recorded for this paper.")

    # ── Published resource estimates ─────────────────────────────────────────
    with tabs[3]:
        st.subheader("Published Resource Estimates")
        st.caption("Resources that theoretical papers calculate an algorithm would need, as "
                   "published — not computed by us. Each estimate rests on its own assumptions "
                   "(error-correction code, physical error rate, hardware architecture), so "
                   "estimates are not directly comparable. Hover a point for its details.")
        est = sub[sub['Data Type'] == 'Theoretical estimate']
        RES_Y = {
            'Physical Qubits Required': lambda r: int_value(r.get('Physical Qubits Required')),
            'Logical Qubits Required': lambda r: int_value(r.get('Logical Qubits Required')),
            'Runtime': lambda r: runtime_hours(r.get('Runtime')),
        }
        RES_X = {
            'Year': lambda r: first_number(r.get('Year')),
            'Problem Size': lambda r: (parse_plain(r.get('Problem Size')) or (None,))[0],
            'Physical Qubits Required': lambda r: int_value(r.get('Physical Qubits Required')),
        }
        r1, r2, r3 = st.columns(3)
        y_label = r1.selectbox("Show", list(RES_Y), key='al_res_y')
        x_label = r2.selectbox("Against", [x for x in RES_X if x != y_label], key='al_res_x')
        present = [a for a in ALGORITHMS if a in set(est['Algorithm Group'])]
        # Problem Size has a different unit per algorithm → one algorithm at a time
        algo_opts = present if x_label == 'Problem Size' else ['All algorithms'] + present
        res_algo = r3.selectbox("Algorithm", algo_opts or ['—'], key='al_res_algo')
        if res_algo in ALGORITHMS:
            est = est[est['Algorithm Group'] == res_algo]
        sizes = sorted({str(v) for v in est['Problem Size'] if not is_empty(v)},
                       key=lambda s: (parse_plain(s) or (0,))[0])
        if sizes:
            pick_sizes = st.multiselect("Problem Size", sizes, default=sizes, key='al_res_sizes',
                                        help="Keep only estimates for the same problem size to "
                                             "compare like with like.")
            est = est[est['Problem Size'].astype(str).isin(pick_sizes)
                      | est['Problem Size'].apply(is_empty)]

        def res_hover(r):
            parts = [f"{c}: {int_text(r.get(c)) if 'Qubits' in c else r.get(c)}"
                     if not is_empty(r.get(c)) else f"{c}: not reported"
                     for c in ('Problem Size', 'Logical Qubits Required',
                               'Physical Qubits Required', 'Runtime')]
            return (base_hover(r) + "<br>" + "<br>".join(parts) +
                    "<br><i>QEC code, error rate, variant: not recorded — see paper</i>")

        t1, t2 = st.columns(2)
        with t1:
            log_y = log_toggle('al_res_logy')
        log_x = (x_label != 'Year') and t2.checkbox(
            "Logarithmic X axis", value=False, key='al_res_logx',
            help="Off (default): linear axis. On: logarithmic axis.")
        fig = go.Figure()
        n, dropped = scatter(fig, est, lambda r: (RES_X[x_label](r), RES_Y[y_label](r)),
                             res_hover, log_x=log_x, log_y=log_y)
        if n:
            xs = xs_of(est, RES_X[x_label])
            ys = xs_of(est, RES_Y[y_label])
            if x_label == 'Year':
                year_axis(fig, 'x', xs)
            else:
                unit = f" ({PROBLEM_SIZE_UNIT[res_algo]})" if x_label == 'Problem Size' else ''
                if log_x:
                    log_axis(fig, 'x', xs, f"{x_label}{unit} (log scale)")
                else:
                    linear_axis(fig, 'x', f"{x_label}{unit}")
            if y_label == 'Runtime':
                if log_y:
                    runtime_axis(fig, 'y', ys)
                else:
                    linear_axis(fig, 'y', 'Runtime (hours)')
            elif log_y:
                log_axis(fig, 'y', ys, f"{y_label} (log scale)")
            else:
                linear_axis(fig, 'y', y_label)
            show(fig, dropped)
            st.caption("Runtimes are converted to one time unit only for drawing; hover shows "
                       "each paper's own value.")
        else:
            st.info("No theoretical estimate reports both of these values for this selection.")

    # ── Device size over time ────────────────────────────────────────────────
    with tabs[4]:
        st.subheader("Experimental Device Size Over Time")
        st.caption("Number of physical qubits of the quantum device used in each experiment, "
                   "as stated in the paper — the size of the hardware, not of the problem. "
                   + legend_note)
        dev = sub[sub['Experimental']].drop_duplicates(['Paper Key', 'Algorithm Group'])
        log_y = log_toggle('al_dev_logy')
        fig = go.Figure()
        n, dropped = scatter(
            fig, dev,
            lambda r: (first_number(r.get('Year')), int_value(r.get('Physical Qubit Count'))),
            lambda r: base_hover(r) + f"<br>Device: {int_text(r.get('Physical Qubit Count'))} "
                                      f"qubits" + (f" · Problem Size: {r.get('Problem Size')}"
                                                   if not is_empty(r.get('Problem Size')) else ''),
            log_y=log_y)
        if n:
            year_axis(fig, 'x', xs_of(dev, lambda r: first_number(r.get('Year'))))
            if log_y:
                log_axis(fig, 'y', xs_of(dev, lambda r: int_value(r.get('Physical Qubit Count'))),
                         f"{DEVICE_QUBITS_LABEL} (log scale)")
            else:
                linear_axis(fig, 'y', DEVICE_QUBITS_LABEL)
            show(fig, dropped)
        else:
            st.info("No Experimental entry reports both a year and a device qubit count.")

    # ── Problem size over time ───────────────────────────────────────────────
    with tabs[5]:
        st.subheader("Problem Size Over Time")
        present = [a for a in ALGORITHMS if a in set(sub['Algorithm Group'])]
        if not present:
            st.info("No approved algorithm in this selection.")
        else:
            algo = st.selectbox("Algorithm", present, key='al_ps_algo')
            unit = PROBLEM_SIZE_UNIT[algo]
            st.caption(
                f"{algo} Problem Size = {PROBLEM_SIZE_MEANING[algo]}. " + legend_note +
                " A filled point is a problem actually run on hardware — often a small or "
                "*compiled* (simplified) version. A hollow point was only calculated or "
                "simulated and has not been run on hardware.")
            fig = go.Figure()
            ps = sub[sub['Algorithm Group'] == algo]
            size_fn = lambda r: (parse_plain(r.get('Problem Size')) or (None,))[0]

            def ps_hover(r):
                compiled = ('<br><i>Title states a compiled version of the algorithm</i>'
                            if 'compiled' in str(r.get('Paper Title', '')).lower() else '')
                return base_hover(r) + f"<br>Problem Size: {r.get('Problem Size')}" + compiled

            log_y = log_toggle('al_ps_logy')
            n, dropped = scatter(fig, ps, lambda r: (first_number(r.get('Year')), size_fn(r)),
                                 ps_hover, log_y=log_y)
            if n:
                year_axis(fig, 'x', xs_of(ps, lambda r: first_number(r.get('Year'))))
                if log_y:
                    log_axis(fig, 'y', xs_of(ps, size_fn), f"Problem Size ({unit}, log scale)")
                else:
                    linear_axis(fig, 'y', f"Problem Size ({unit})")
                show(fig, dropped)
            else:
                st.info(f"No {algo} entry reports a problem size.")

    # ── Noise: algorithm papers vs. hardware papers ──────────────────────────
    with tabs[6]:
        st.subheader("Hardware & Noise: Algorithm Papers vs. Hardware-Characterization Papers")
        st.caption("Compares, per platform, the hardware values in three sources: hardware-"
                   "characterization papers, the devices used in algorithm experiments, and the "
                   "hardware assumed by theoretical and simulation papers. It shows whether "
                   "algorithm papers use or assume hardware that has been demonstrated.")
        noise_cols = [c for c in ALGO_HW_COLS + ALGO_PHOTONIC_COLS if c in sub.columns]
        param = st.selectbox("Parameter", noise_cols,
                             index=noise_cols.index('Two-Qubit Gate Fidelity')
                             if 'Two-Qubit Gate Fidelity' in noise_cols else 0,
                             key='al_noise_param')
        unit = ALGO_NOISE_UNITS.get(param, '')
        log_y = log_toggle('al_noise_logy')
        hw_plats = [p for p in plats if p in PLATFORMS]
        groups = {'Hardware-characterization papers': ([], [], [], '#90A4AE'),
                  'Algorithm papers (measured)': ([], [], [], '#FB8C00'),
                  'Algorithm papers (assumed)': ([], [], [], '#FFCC80')}

        def add(g, plat, v, hover):
            groups[g][0].append(_plat_short(plat))
            groups[g][1].append(v)
            groups[g][2].append(hover)

        if unit in ('µs', '%'):
            for p in hw_plats:
                hdf = dm.dfs.get(p, pd.DataFrame())
                col = dm.match_col(hdf, PARAM_KW.get(param, param)) if not hdf.empty else None
                if not col:
                    continue
                for _, hr in hdf.iterrows():
                    v = extract_numeric(hr.get(col), as_unit=unit)
                    if v is not None:
                        add('Hardware-characterization papers', p, v,
                            paper_hover(hr.get('Paper Title', ''), hr.get('Authors'),
                                        f"{_plat_short(p)} · {int_text(hr.get('Year'))} · "
                                        f"hardware database<br>{param}: {fmt_value(v, unit)}"))
        one_per_paper = sub.drop_duplicates(['Paper Key', 'Data Type', 'Platform'])
        for _, r in one_per_paper.iterrows():
            v = noise_value(r.get(param), unit)
            if v is None:
                continue
            measured = r['Experimental'] and get_score(str(r.get(param))) is not None
            if r['Experimental'] and r.get('Hardware DB'):
                continue  # same paper already counted in the hardware-database box
            g = 'Algorithm papers (measured)' if measured else 'Algorithm papers (assumed)'
            add(g, r['Platform'], v, base_hover(r) + f"<br>{param}: {r.get(param)}")
        if any(groups[g][1] for g in groups if g != 'Hardware-characterization papers'):
            fig = go.Figure()
            all_vals = []
            for name, (xs, ys, hv, color) in groups.items():
                if ys:
                    all_vals += ys
                    fig.add_trace(go.Box(x=xs, y=ys, name=name, marker_color=color,
                                         boxpoints='all', jitter=0.6, pointpos=0,
                                         marker=dict(size=6, opacity=0.75),
                                         customdata=hv, hoveron='points',
                                         hovertemplate="%{customdata}<extra></extra>"))
            fig.update_layout(boxmode='group', boxgap=0.35, boxgroupgap=0.15, height=560,
                              plot_bgcolor='#F9F9F9',
                              showlegend=False, margin=dict(t=20, r=20))
            if log_y:
                log_axis(fig, 'y', all_vals, f"{param} ({unit}, log scale)")
                scale_note = "Logarithmic axis."
            else:
                linear_axis(fig, 'y', f"{param} ({unit})", suffix='%' if unit == '%' else '')
                scale_note = ("Linear axis. When one platform's values are much larger than "
                              "another's (e.g. coherence times), the smaller ones sit near zero; "
                              "tick 'Logarithmic Y axis' to spread them out."
                              if unit == 'µs' else "Linear axis.")
            st.plotly_chart(fig, use_container_width=True)
            st.markdown(" &nbsp;&nbsp; ".join(
                f"<span style='color:{groups[g][3]}; font-size:18px;'>■</span> {g}"
                for g in groups if groups[g][1]), unsafe_allow_html=True)
            counts = ", ".join(f"{g}: {len(groups[g][1])}" for g in groups)
            st.caption(f"{scale_note} Points per group — {counts}. With few points in a group, "
                       "the box shows the individual values rather than a trend.")
        else:
            st.info(f"No Algorithms & Noise entry reports {param} for this selection.")


# Column name to look up in the hardware databases (Photonics.xlsx has a longer header)
PARAM_KW = {'HOM Visibility': 'HOM Visibility', 'Detector Efficiency': 'Detector Efficiency'}


# ─── Add Paper (PDF) — shared, writes only to the local web copy ────────────

PAPER_KINDS = {
    'Hardware characterization (quantum-eval)': SKILL_HARDWARE,
    'Algorithms & Noise (ALGONOISE)': SKILL_ALGO,
    'Not sure — let Claude decide': None,
}


def build_prompt(pdf_path, skill):
    if skill == SKILL_ALGO:
        intro = (f"Please run the {SKILL_ALGO} skill (ALGONOISE — Algorithms & Noise) on this "
                 f"paper. Follow {ALGO_INSTRUCTIONS_PATH.name} (latest version), read in full:\n")
    elif skill == SKILL_HARDWARE:
        intro = (f"Please run the {SKILL_HARDWARE} skill on this paper. Follow "
                 f"{INSTRUCTIONS_PATH.name}, read in full:\n")
    else:
        intro = (
            "This paper must be evaluated with ONE of two skills. First decide which one:\n"
            f"- {SKILL_ALGO} (ALGONOISE, instructions: {ALGO_INSTRUCTIONS_PATH.name}): the "
            "paper is about one of the five approved algorithms (Shor, QAOA, VQE, Grover, QPE) "
            "— run on hardware, simulated, or with a resource estimate.\n"
            f"- {SKILL_HARDWARE} (instructions: {INSTRUCTIONS_PATH.name}): the paper's main "
            "result is characterizing the hardware itself (coherence times, gate or readout "
            "fidelity, a new gate or readout scheme).\n"
            "Tell me which skill you chose and why, then run it on this paper:\n"
        )
    skill_field = skill or "<the skill you used>"
    per_row = ""
    if skill != SKILL_HARDWARE:
        per_row = (f"For {SKILL_ALGO}: save one file per row (one per algorithm and Data Type), "
                   "named <platform>_<algorithm>_<short-title-slug>.json; put \"Data Type\", "
                   "\"Algorithm\" and the other columns inside \"parameters\", exactly as in "
                   "the instructions.\n")
    return (
        f"{intro}"
        f"@\"{pdf_path}\"\n\n"
        f"After extracting the parameters, do NOT write directly to any database — "
        f"the user wants to review the extracted values first.\n\n"
        f"Instead, save the extracted data as a JSON file inside this folder "
        f"(create it if it does not already exist):\n"
        f"{PENDING_DIR}\n\n"
        f"Name the file <platform>_<short-title-slug>.json and use exactly this structure:\n"
        "{\n"
        f'  "skill": "{skill_field}",\n'
        '  "platform": "<platform name>",\n'
        '  "paper_title": "<title>",\n'
        '  "authors": "<authors>",\n'
        '  "institution": "<institution>",\n'
        '  "year": <year as integer>,\n'
        '  "parameters": {"<column name>": "<value string>", ...}\n'
        "}\n"
        f"{per_row}"
    )


def list_pending_files():
    if not PENDING_DIR.is_dir():
        return []
    files = [f for f in PENDING_DIR.iterdir() if f.suffix == '.json' and f.is_file()]
    files.sort(key=lambda f: f.stat().st_mtime, reverse=True)
    return files


def page_add_paper(dm: DataManager):
    st.header("📄 Add Paper to Database")
    st.info(
        "**This database is shared** — once a paper is approved here, every visitor to "
        "this dashboard sees it immediately (everyone reads/writes the same web copy).\n\n"
        "**How it works:**\n"
        "1. Upload a PDF below.\n"
        "2. Copy the generated prompt and paste it into your own Claude Code "
        "(no API key needed — it uses your own Claude Code authentication).\n"
        "3. Claude Code extracts the parameters and saves them for review.\n"
        "4. Come back here, click **Check for Extracted Data**, review/edit, then "
        "**Approve & Save**."
    )

    ss = st.session_state

    # ── Step 1: upload PDF ──────────────────────────────────────────────────
    st.subheader("Step 1 — Upload PDF")
    uploaded = st.file_uploader("Choose a PDF", type=['pdf'], key='pdf_uploader')
    if uploaded is not None:
        save_path = UPLOAD_DIR / uploaded.name
        with open(save_path, 'wb') as f:
            f.write(uploaded.getbuffer())
        ss['current_pdf_path'] = str(save_path)
        st.success(f"Saved: {uploaded.name}")

    if ss.get('current_pdf_path'):
        st.subheader("Step 2 — What kind of paper is it?")
        kind = st.radio("Paper type", list(PAPER_KINDS), key='paper_kind', horizontal=True)
        st.caption(
            f"**Hardware characterization** → `{SKILL_HARDWARE}`: the paper measures the hardware "
            "itself (T₁/T₂, gate or readout fidelity, a new gate or readout scheme).  \n"
            f"**Algorithms & Noise (ALGONOISE)** → `{SKILL_ALGO}`: the paper is about Shor, QAOA, "
            "VQE, Grover or QPE — run on a device, simulated, or with a resource estimate. It "
            "records the Data Type, the device's hardware & noise values, its qubit count and "
            "the algorithm resources (problem size, qubits required, runtime).  \n"
            "**Not sure**: Claude reads the paper, picks the skill, and tells you why."
        )

        chosen_skill = PAPER_KINDS[kind]
        instr = [p for p, sk in ((INSTRUCTIONS_PATH, SKILL_HARDWARE),
                                 (ALGO_INSTRUCTIONS_PATH, SKILL_ALGO))
                 if p.exists() and chosen_skill in (sk, None)]
        if instr:
            st.markdown("**Skill instructions (latest version)** — give them to Claude Code "
                        "together with the prompt:")
            dl = st.columns(len(instr))
            for col, path in zip(dl, instr):
                col.download_button(f"⬇ {path.name}", path.read_bytes(), file_name=path.name,
                                    mime='text/markdown', key=f'dl_{path.stem}')

        st.subheader("Step 3 — Copy & Paste into Claude Code")
        prompt = build_prompt(ss['current_pdf_path'], PAPER_KINDS[kind])
        st.code(prompt, language='text')
        st.caption("Click the copy icon in the top-right of the box above, "
                  "then paste into Claude Code and press Enter.")

    # ── Step 4: load & review pending extraction ────────────────────────────
    st.subheader("Step 4 — Load & Review Extracted Data")
    if st.button("🔍 Check for Extracted Data"):
        files = list_pending_files()
        ss['pending_files'] = [str(f) for f in files]
        if not files:
            st.warning("No extracted data found yet. Make sure Claude Code finished "
                      "and saved a JSON file into the pending_review folder.")

    pending_files = ss.get('pending_files', [])
    if pending_files:
        chosen = st.selectbox("Extracted file", pending_files,
                              format_func=lambda p: Path(p).name, key='chosen_pending')
        try:
            with open(chosen, encoding='utf-8') as f:
                data = json.load(f)
        except Exception as e:
            st.error(f"Could not read file: {e}")
            data = None

        if data is not None:
            skill = data.get('skill') if data.get('skill') in (SKILL_HARDWARE, SKILL_ALGO) \
                else SKILL_HARDWARE
            target = ("Algorithms & Noise database" if skill == SKILL_ALGO
                      else "hardware database of the selected platform")
            st.markdown(f"Extracted with **`{skill}`** → will be saved to the **{target}**.")
            st.markdown("**Review and edit before saving:**")
            c1, c2 = st.columns(2)
            plat_opts = ALGO_PLATFORMS if skill == SKILL_ALGO else PLATFORMS
            platform = c1.selectbox("Platform", plat_opts,
                                    index=plat_opts.index(data.get('platform')) if data.get('platform') in plat_opts else 0,
                                    key='rv_platform')
            year = c2.text_input("Year", str(data.get('year', '')), key='rv_year')
            title = st.text_input("Paper Title", data.get('paper_title', ''), key='rv_title')
            authors = st.text_input("Authors", data.get('authors', ''), key='rv_authors')
            institution = st.text_input("Research Group / Institution",
                                        data.get('institution', ''), key='rv_inst')

            st.markdown("**Extracted Parameters** (edit values directly in the table):")
            params = data.get('parameters', {}) or {}
            param_df = pd.DataFrame(
                [{'Parameter': k, 'Value': v, 'Score': get_score(str(v)),
                  'Deducted for': deductions_text(str(v))} for k, v in params.items()]
            )
            edited = st.data_editor(
                param_df, num_rows="dynamic", use_container_width=True, key='rv_params_editor',
                column_config={
                    "Score": st.column_config.NumberColumn("Reliability Score", disabled=True),
                    "Deducted for": st.column_config.TextColumn("Deducted for", disabled=True),
                },
            )
            render_flag_legend()

            if st.button("✅ Approve & Save to Database", type="primary"):
                ss['review_payload'] = {
                    'skill': skill,
                    'platform': platform,
                    'paper_title': title.strip(),
                    'authors': authors.strip(),
                    'institution': institution.strip(),
                    'year': int(year) if year.strip().isdigit() else year.strip(),
                    'parameters': {row['Parameter']: row['Value'] for _, row in edited.iterrows()
                                  if row['Parameter'] and str(row['Value']).strip()},
                    'source_file': chosen,
                }
                ss['show_confirm'] = True

    # ── Confirmation step ────────────────────────────────────────────────────
    if ss.get('show_confirm') and ss.get('review_payload'):
        payload = ss['review_payload']
        st.warning("**Please confirm the technology and parameters are correct before "
                  "they are written to the shared database.**")
        st.markdown(f"**Platform:** {payload['platform']}")
        st.markdown(f"**Paper:** {payload['paper_title']}")
        st.markdown(f"**Year:** {payload['year']}")
        st.markdown("**Parameters that will be written:**")
        for name, val in payload['parameters'].items():
            sc = get_score(str(val))
            flag = " ⚠ low score" if (sc is not None and sc < SCORE_WARN) else ""
            why = deductions_text(str(val))
            why = f" — *{why}*" if why and why != 'No deductions' else ""
            st.markdown(f"- **{name}:** {val}{flag}{why}")

        cc1, cc2 = st.columns(2)
        if cc1.button("✅ Yes, these are correct"):
            ss['show_confirm'] = False
            ss['show_journal_url'] = True
        if cc2.button("✖ No, let me edit"):
            ss['show_confirm'] = False
            ss['review_payload'] = None

    # ── Journal / URL step ───────────────────────────────────────────────────
    if ss.get('show_journal_url') and ss.get('review_payload'):
        payload = ss['review_payload']
        st.subheader("Journal & Source Link")
        st.caption(f"For: {payload['paper_title']}")
        journal = st.text_input("Journal", key='jr_journal',
                                placeholder="e.g. Nature, Physical Review Letters, arXiv …")
        url = st.text_input("URL (link to the paper)", key='jr_url', placeholder="https://...")
        st.caption("Both fields can be left blank and filled in later directly in Excel.")

        if st.button("💾 Save with these details", type="primary"):
            payload['journal'] = journal.strip()
            payload['url'] = url.strip()
            # Store the approved paper in session state only.
            # In the deployed version each user has their own session — additions
            # are visible only to that user for the duration of their session and
            # are not written to the shared database or shown to other visitors.
            if 'session_papers' not in ss:
                ss['session_papers'] = []
            ss['session_papers'].append(payload)
            # archive the pending JSON locally if it exists
            try:
                src = Path(payload['source_file'])
                if src.exists():
                    src.replace(PROCESSED_DIR / src.name)
            except Exception:
                pass
            st.success(
                f"✅ '{payload['paper_title']}' has been saved to your session. "
                f"It is visible to you for the rest of this session. "
                f"Other visitors to the dashboard see the shared baseline database only."
            )
            for k in ['show_journal_url', 'review_payload', 'show_confirm',
                     'pending_files', 'current_pdf_path']:
                ss.pop(k, None)

    # Show papers added this session
    if ss.get('session_papers'):
        st.divider()
        st.markdown(f"**Papers added this session ({len(ss['session_papers'])}):**")
        for sp in ss['session_papers']:
            kind = ("Algorithms & Noise" if sp.get('skill') == SKILL_ALGO
                    else "hardware characterization")
            st.markdown(f"- {sp.get('paper_title','(untitled)')} — "
                       f"{sp.get('platform','')} — {sp.get('year','')} — {kind}")


# ─── Digital Twin (Shor) ──────────────────────────────────────────────────────

def _fmt_param(key, v):
    if v is None:
        return '—'
    if tw.HW_UNIT[key] == '%':
        return f"{v:.4f}".rstrip('0').rstrip('.') + '%'
    if v < 1:
        return f"{v * 1000:g} ns"
    if v >= 1e6:
        return f"{v / 1e6:g} s"
    if v >= 1000:
        return f"{v / 1000:g} ms"
    return f"{v:g} µs"


def _short(text, n=60):
    text = str(text)
    return text if len(text) <= n else text[:n - 1] + '…'


def _twin_param_picker(key, cands, model, wkey):
    """One hardware parameter: best reported value (default), any database value, the
    reference paper's own assumption, or a manual (hypothetical) value.
    Returns (value, source dict)."""
    label = tw.HW_LABEL[key]
    best = tw.best_candidate(cands, key)
    opts, sources = [], []
    if best:
        opts.append(f"Best reported: {_fmt_param(key, best['value'])} — "
                    f"{_short(best['paper'], 45)} ({best['year']})")
        sources.append(dict(best, kind='Best reported value in the database'))
    for c in cands.get(key, []):
        warn = ' ⚠ low score' if c['score'] < SCORE_WARN else ''
        col = f" [{c['column']}]" if key == 't2' else ''
        opts.append(f"{_fmt_param(key, c['value'])}{col} — {_short(c['paper'], 45)} "
                    f"({c['year']}) · score {c['score']}{warn}")
        sources.append(dict(c, kind='Database value'))
    if key in model.ref_hw:
        ref_v, ref_where = model.ref_hw[key]
        opts.append(f"Reference paper assumption: {_fmt_param(key, ref_v)} ({model.short})")
        sources.append({'value': ref_v, 'paper': model.title, 'year': model.year, 'score': None,
                        'db': 'Algorithms & Noise.xlsx',
                        'kind': f"Assumption of the reference paper — {ref_where}"})
    opts.append("Manual value (hypothetical)")
    sources.append(None)
    if not best:
        st.caption(f"No usable *{label}* value in the database for this platform.")

    choice = st.selectbox(label, range(len(opts)), format_func=lambda i: opts[i],
                          key=f"{wkey}_sel_{key}")
    src = sources[choice]
    if src is None:
        start = best['value'] if best else model.ref_hw.get(key, (1.0, ''))[0]
        if tw.HW_UNIT[key] == '%':
            v = st.number_input(f"{label} (%) — manual", min_value=50.0, max_value=99.9999,
                                value=float(start), step=0.01, format="%.4f",
                                key=f"{wkey}_man_{key}")
        else:
            v = st.number_input(f"{label} (µs) — manual", min_value=0.001, value=float(start),
                                step=1.0, format="%.3f", key=f"{wkey}_man_{key}")
        src = {'value': v, 'paper': '—', 'year': None, 'score': None, 'db': '—',
               'kind': 'Manual value entered on the site (hypothetical — not from a paper)'}
    return src['value'], src


def _twin_settings(model, wkey, n_widget=True):
    s = model.defaults()
    if n_widget:
        if len(model.n_options) > 1:
            s['n_bits'] = st.select_slider("Number to factor — size n (bits)",
                                           options=model.n_options, value=model.n_default,
                                           key=f"{wkey}_n")
        else:
            st.markdown(f"**Number to factor:** n = {model.n_default} bits (the only size in "
                        "this paper)")
    if model.numeric_settings or model.choice_settings:
        with st.expander("Model settings (advanced)"):
            for k, label, d, opts in model.choice_settings:
                s[k] = st.radio(label, list(opts), index=list(opts).index(d),
                                format_func=lambda x, o=opts: o[x], key=f"{wkey}_{k}")
            for k, label, d, mn, step, help_ in model.numeric_settings:
                s[k] = st.number_input(label, min_value=mn, value=float(d), step=step,
                                       help=help_, key=f"{wkey}_{k}")
    return s


def _twin_metrics(r):
    c = st.columns(4)
    lq = r.get('logical_qubits')
    c[0].metric("Logical qubits", tw.fmt_count(lq) if lq else '—')
    c[1].metric("Code distance d", '—' if r.get('d') is None else r['d'])
    c[2].metric("Physical qubits", tw.fmt_count(r.get('physical_qubits')))
    c[3].metric("Estimated runtime", tw.fmt_time(r.get('runtime_s')))


def _twin_parts_chart(parts, unit, title):
    fig = go.Figure(go.Bar(
        x=list(parts.values()), y=list(parts.keys()), orientation='h',
        marker_color=['#9DB4D3', '#4C78A8', '#E45756', '#72B7B2'][:len(parts)],
        text=[f"{v:,.3g} {unit}" for v in parts.values()], textposition='auto',
        hovertemplate="%{y}: %{x:,.3g} " + unit + "<extra></extra>"))
    fig.update_layout(height=60 + 50 * len(parts), margin=dict(l=10, r=10, t=10, b=40),
                      showlegend=False)
    linear_axis(fig, 'x', title)
    fig.update_yaxes(autorange='reversed')
    st.plotly_chart(fig, use_container_width=True)


def _twin_status(r):
    notes = r.get('notes', [])
    if r['status'] == 'infeasible':
        st.error("**Not feasible in this model.** " + " ".join(notes))
    elif r['status'] == 'warn':
        st.warning(" ".join(notes), icon="⚠️")
    elif notes:
        st.info(" ".join(notes), icon="ℹ️")


def _twin_best_config(model, cands):
    """Default twin configuration: best database value of every input, or the paper's own
    assumption where the database has none. Returns (hw, missing keys)."""
    hw, missing = {}, []
    for k in model.inputs:
        b = tw.best_candidate(cands, k)
        if b:
            hw[k] = b['value']
        elif k in model.ref_hw:
            hw[k] = model.ref_hw[k][0]
            missing.append(k)
        else:
            hw[k] = None
            missing.append(k)
    return hw, missing


def _twin_apply(hw, s, key, value):
    hw2, s2 = dict(hw), dict(s)
    (hw2 if key in hw2 else s2)[key] = value
    return hw2, s2


def _twin_whatif(model, hw, s, r, wkey):
    st.markdown("Change **one** parameter of the twin configured in *Twin & Results* and "
                "re-run the same calculation. Everything else stays as configured there.")
    opts = {k: f"{tw.HW_LABEL[k]} ({tw.HW_UNIT[k]})" for k in model.inputs}
    opts.update({k: label for k, label, *_ in model.numeric_settings})
    if len(model.n_options) > 1:
        opts['n_bits'] = 'Problem size n (bits)'
    key = st.selectbox("Parameter to change", list(opts), format_func=lambda k: opts[k],
                       key=f"{wkey}_wi_key")
    base_v = hw[key] if key in hw else s[key]
    if key == 'n_bits':
        others = [n for n in model.n_options if n != base_v]
        new_v = st.select_slider("New value", options=model.n_options, value=others[0],
                                 key=f"{wkey}_wi_n")
    elif key in tw.HW_UNIT and tw.HW_UNIT[key] == '%':
        new_v = st.number_input("New value (%)", min_value=50.0, max_value=99.9999,
                                value=float(min(99.99, base_v + (100 - base_v) / 2)),
                                step=0.01, format="%.4f", key=f"{wkey}_wi_{key}")
    else:
        new_v = st.number_input("New value", min_value=0.001, value=float(base_v) / 2,
                                step=1.0, format="%.4g", key=f"{wkey}_wi_{key}")
    hw2, s2 = _twin_apply(hw, s, key, new_v)
    r2 = model.compute(hw2, s2)

    def _row(name, f):
        return {'Quantity': name, 'Twin (baseline)': f(r), 'What-If': f(r2)}

    rows = [
        {'Quantity': opts[key], 'Twin (baseline)': f"{base_v:g}", 'What-If': f"{new_v:g}"},
        _row('Status', lambda x: {'ok': 'feasible in the model', 'warn': 'outside the paper\'s '
                                  'validity', 'infeasible': 'NOT feasible'}[x['status']]),
        _row('Code distance d', lambda x: '—' if x.get('d') is None else str(x['d'])),
        _row('Cycle / pulse time', lambda x: f"{x['t_cycle_us']:,.4g} µs"),
        _row('Physical qubits', lambda x: tw.fmt_count(x.get('physical_qubits'))),
        _row('Runtime', lambda x: tw.fmt_time(x.get('runtime_s'))),
    ]
    st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
    if r.get('physical_qubits') and r2.get('physical_qubits') and r.get('runtime_s') and r2.get('runtime_s'):
        st.markdown(f"**Effect of this one change:** physical qubits "
                    f"×{r2['physical_qubits'] / r['physical_qubits']:.2f}, runtime "
                    f"×{r2['runtime_s'] / r['runtime_s']:.2f}.")

    st.markdown("**Sweep — the same parameter over a range**")
    is_pct = key in tw.HW_UNIT and tw.HW_UNIT[key] == '%'
    if key == 'n_bits':
        xs = list(model.n_options)
    elif is_pct:
        xs = list(100 - np.logspace(np.log10(0.002), np.log10(1.5), 60))
    else:
        b = max(float(base_v), 1e-3)
        xs = list(np.logspace(np.log10(b / 100), np.log10(b * 10), 60))
    pts = []
    for x in xs:
        hx, sx = _twin_apply(hw, s, key, x)
        rx = model.compute(hx, sx)
        if rx['status'] != 'infeasible' and rx.get('runtime_s'):
            pts.append((x, rx.get('physical_qubits'), rx['runtime_s'] / 3600))
    if not pts:
        st.warning("No point of this range is feasible in this model.")
        return
    xv = [100 - p[0] for p in pts] if is_pct else [p[0] for p in pts]
    base_x = 100 - base_v if is_pct else base_v
    x_title = (f"{tw.HW_LABEL[key].replace(' fidelity', '')} error = 100% − fidelity "
               f"(%, log scale)" if is_pct else opts[key] + ('' if key == 'n_bits' else ' (log scale)'))
    g1, g2 = st.columns(2)
    for col, idx, title in ((g1, 1, 'Physical qubits'), (g2, 2, 'Runtime')):
        ys = [p[idx] for p in pts]
        fig = go.Figure(go.Scatter(x=xv, y=ys, mode='lines+markers' if key == 'n_bits' else 'lines',
                                   line=dict(color='#4C78A8', width=2),
                                   hovertemplate="%{x:.4g} → %{y:.3g}<extra></extra>"))
        fig.add_vline(x=base_x, line_dash='dash', line_color='#E45756',
                      annotation_text='twin', annotation_position='top')
        if key == 'n_bits':
            linear_axis(fig, 'x', x_title)
        else:
            log_axis(fig, 'x', xv, x_title)
        if idx == 1:
            log_axis(fig, 'y', ys, 'Physical qubits (log scale)')
        else:
            runtime_axis(fig, 'y', ys)
        fig.update_layout(height=360, margin=dict(l=10, r=10, t=30, b=40), title=title,
                          showlegend=False)
        with col:
            st.plotly_chart(fig, use_container_width=True)
    flat_q = len({round(p[1] or 0, 3) for p in pts}) == 1
    flat_t = len({round(p[2], 9) for p in pts}) == 1
    msgs = ["Points that are not feasible in the model are left out."]
    if flat_q:
        msgs.append("This parameter does not change the qubit count in this paper's model.")
    if flat_t:
        msgs.append("This parameter does not change the runtime in this paper's model.")
    if is_pct and not flat_q:
        msgs.append("Steps in the qubit curve are code-distance steps (d changes by 2).")
    st.caption(" ".join(msgs))


def _twin_methodology():
    """The methodology note (twin_methodology.md), rendered with math, plus its PDF."""
    here = os.path.dirname(os.path.abspath(__file__))
    pdf = os.path.join(here, 'twin_methodology.pdf')
    if os.path.exists(pdf):
        with open(pdf, 'rb') as f:
            st.download_button("⬇️ Download as PDF", f.read(),
                               file_name="Digital_Twin_Shor_Methodology.pdf",
                               mime="application/pdf", key="tw_method_pdf")
    md = os.path.join(here, 'twin_methodology.md')
    if not os.path.exists(md):
        st.warning("The methodology file (twin_methodology.md) is missing from the app folder.")
        return
    with open(md, encoding='utf-8') as f:
        st.markdown(f.read())


def page_digital_twin(dm: DataManager):
    st.title("🧬 Digital Twin — Shor Resource Estimation")
    st.markdown(
        "A **classical calculation** (no quantum simulation). It takes hardware parameters "
        "**measured and published in the papers of this database** and runs the resource "
        "calculation of a **published Shor paper** on them: how many qubits, how long, and what "
        "limits it. Every paper builds its computer differently, so every paper has its own "
        "calculation, checked against that paper's own result (*Validation* tab).")
    st.info(
        "**The twin is a hypothetical device.** Its parameters can come from different papers — "
        "each one was demonstrated, but never all together on one machine. Every value keeps "
        "its source. Results are valid only within the model and assumptions of the selected "
        "paper (*Model & Assumptions* tab). Photonics is not included.", icon="ℹ️")

    c1, c2 = st.columns([1, 2])
    platform = c1.selectbox("Platform", tw.TWIN_PLATFORMS, key="tw_platform")
    models = tw.MODELS_BY_PLATFORM[platform]
    model = c2.selectbox(
        "Reference paper (its calculation is used)", models,
        format_func=lambda m: f"{m.short} — {_short(m.title, 70)}"
                              + ('' if m.coverage == 'full' else '  · partial model'),
        key=f"tw_model_{platform}")
    wkey = f"tw_{model.key}"
    st.caption(f"{model.summary}  ·  arXiv:{model.arxiv}  ·  "
               + ("**Full model** — the paper's formulas are implemented." if model.coverage == 'full'
                  else "**Partial model** — the paper does not give everything needed; see "
                       "*Model & Assumptions* for what is and is not modelled."))

    cands = tw.hardware_candidates(dm, platform)
    tabs = st.tabs(["Twin & Results", "What-If", "Validation", "Model & Assumptions",
                    "All Papers Overview", "📄 Methodology (paper)"])

    with tabs[0]:
        st.subheader("1. Problem and model settings")
        s = _twin_settings(model, wkey)
        st.subheader(f"2. Hardware — {platform}")
        st.caption("Default for every parameter: the best value reported in the database with "
                   f"reliability score ≥ {SCORE_WARN}. Pick any other published value, the "
                   "reference paper's own assumption, or a manual (hypothetical) value. Only the "
                   "parameters this paper's calculation uses are shown.")
        hw, srcs = {}, {}
        cols = st.columns(2)
        for i, key in enumerate(model.inputs):
            with cols[i % 2]:
                hw[key], srcs[key] = _twin_param_picker(key, cands, model, wkey)
        r = model.compute(hw, s)

        st.subheader("3. Results")
        _twin_status(r)
        _twin_metrics(r)
        f1, f2, f3 = st.columns(3)
        with f1:
            st.markdown("**Physical error rate**")
            th = r.get('p_th')
            st.markdown(f"p = {100 * r['p_phys']:.4f}%" + (
                f" — threshold {100 * th:.2f}% → " + ("below ✅" if r['below_threshold'] else "NOT below ❌")
                if th else ""))
        with f2:
            st.markdown("**Qubits vs. largest device in the database**")
            largest = tw.largest_demonstrated_qubits(dm, platform)
            if largest and r.get('physical_qubits'):
                st.markdown(f"{tw.fmt_count(r['physical_qubits'])} needed vs. {largest[0]:,} "
                            f"used in *{_short(largest[1], 50)}* ({largest[2] or ''}) → "
                            f"**×{r['physical_qubits'] / largest[0]:,.0f}**")
            else:
                st.markdown("—")
        with f3:
            st.markdown("**What limits the runtime**")
            st.markdown(r.get('limiting', '—'))
        if r.get('cycle_parts_us'):
            _twin_parts_chart(r['cycle_parts_us'], 'µs', 'Time per error-correction cycle (µs)')
        if r.get('op_parts_s'):
            _twin_parts_chart({k: v * 1e3 for k, v in r['op_parts_s'].items()}, 'ms',
                              'Time per lookup-addition (ms)')

        st.markdown("**Hardware configuration of this twin**")
        rows = [{'Parameter': tw.HW_LABEL[k], 'Value': _fmt_param(k, hw[k]),
                 'Source paper': srcs[k]['paper'], 'Year': srcs[k]['year'] or '',
                 'Score': '' if srcs[k]['score'] is None else srcs[k]['score'],
                 'Database': srcs[k]['db'], 'Kind': srcs[k]['kind']} for k in model.inputs]
        st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
        papers = {v['paper'] for v in srcs.values() if v['paper'] not in ('—', '')}
        if len(papers) > 1:
            st.caption(f"⚠️ Hypothetical combination: these values come from {len(papers)} "
                       "different papers and were never demonstrated together on one device.")
        if s.get('error_mode') == '2q' and 'fro' in model.inputs:
            st.caption("Readout fidelity enters the calculation only in the 'worst of' error mode "
                       "(Model settings).")
        with st.expander("Calculation steps (every intermediate value)"):
            st.markdown("\n".join(f"{i}. {line}" for i, line in enumerate(r['steps'], 1)))

    with tabs[1]:
        _twin_whatif(model, hw, s, r, wkey)

    with tabs[2]:
        rows, text = model.validation()
        st.markdown(f"**Check of the calculation against its source:** *{model.title}* "
                    f"({model.short}, arXiv:{model.arxiv}). The calculation is run with the "
                    "paper's own assumptions and compared with the results the paper publishes.")
        st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
        st.markdown(text)

    with tabs[3]:
        st.markdown("**Flow of the twin:** 1. Problem (n bits) → 2. Hardware from the database → "
                    "3. Reference paper's model → 4. Resource calculation → 5. Results & What-If")
        st.markdown(f"**{model.short}** — {model.summary}")
        st.markdown("**Numbers and formulas taken from the paper**")
        st.dataframe(pd.DataFrame(model.reference, columns=['Quantity', 'Value / formula',
                                                            'Where in the paper']),
                     use_container_width=True, hide_index=True)
        st.markdown("**Assumptions of the twin**")
        st.dataframe(pd.DataFrame(model.assumptions, columns=['Item', 'What the twin does']),
                     use_container_width=True, hide_index=True)
        st.markdown(f"**Hardware values** come only from the project databases (`{platform}.xlsx` "
                    "and Experimental rows of `Algorithms & Noise.xlsx`). Nothing is filled in from "
                    "outside the database; a manual value is always labelled as hypothetical.")

    with tabs[4]:
        st.markdown("Every Shor paper of the database that the twin implements, side by side: the "
                    "paper's own published result, the twin run with the paper's assumptions "
                    "(validation), and the twin run with the **best values in the database** for "
                    "that platform.")
        algo = dm.algo_df
        rows = []
        for m in tw.MODELS:
            prow = algo[algo['Paper Title'].apply(norm_title) == norm_title(m.title)] \
                if not algo.empty else pd.DataFrame()
            paper_q = int_text(prow.iloc[0].get('Physical Qubits Required')) if not prow.empty else ''
            paper_t = prow.iloc[0].get('Runtime') if not prow.empty else ''
            mc = tw.hardware_candidates(dm, m.platform)
            hwb, missing = _twin_best_config(m, mc)
            if any(v is None for v in hwb.values()):
                rb = None
            else:
                rb = m.compute(hwb, m.defaults())
            rows.append({
                'Platform': m.platform, 'Paper': m.short, 'Model': m.coverage,
                'n (bits)': m.n_default,
                'Paper: qubits': paper_q or '—',
                'Paper: runtime': '—' if is_empty(paper_t) else paper_t,
                'Twin, best DB values: qubits': tw.fmt_count(rb.get('physical_qubits')) if rb else '—',
                'Twin, best DB values: runtime': tw.fmt_time(rb.get('runtime_s')) if rb else '—',
                'Twin status': ({'ok': 'feasible', 'warn': 'outside paper validity',
                                 'infeasible': 'not feasible'}[rb['status']] if rb else 'missing data'),
                'Not in DB (paper value used)': ', '.join(tw.HW_LABEL[k] for k in missing) or '—',
            })
        st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
        st.caption("Paper values are the Physical Qubits Required / Runtime cells of the "
                   "Algorithms & Noise database. Different papers use different architectures and "
                   "assumptions, so compare platforms with care — the Validation tab of each paper "
                   "shows how well its calculation is reproduced.")

    with tabs[5]:
        _twin_methodology()


# ─── Platform Ranking ─────────────────────────────────────────────────────────

def _rank_fmt(v, unit):
    if v is None or (isinstance(v, float) and np.isnan(v)):
        return '—'
    if unit == '%':
        return f"{v:.3f}".rstrip('0').rstrip('.') + '%'
    if v >= 1e6:
        return f"{v / 1e6:.3g} s"
    if v >= 1e3:
        return f"{v / 1e3:.3g} ms"
    if v < 1:
        return f"{v * 1e3:.3g} ns"
    return f"{v:.3g} µs"


def page_ranking(dm: DataManager):
    st.header("🏆 Platform Ranking — which platform is better, and in what")
    st.markdown(
        "For every parameter, each platform gets the **mean of all its values in the database**, "
        "and the platforms are ranked by that mean (higher fidelity / coherence / efficiency is "
        "better; shorter time is better). Median, best value and the number of papers are shown "
        "next to it, so you can see how solid each ranking is.")
    c1, c2, c3 = st.columns([1, 1, 2])
    only_reliable = c1.checkbox(f"Only values with score ≥ {SCORE_WARN}", value=True, key='rk_score')
    include_algo = c2.checkbox("Include values measured in algorithm papers", value=True,
                               key='rk_algo',
                               help="Experimental rows of Algorithms & Noise: device values measured "
                                    "during an algorithm run. A paper is counted once per parameter.")
    platforms = c3.multiselect("Platforms", PLATFORMS, default=PLATFORMS, key='rk_platforms')
    if not platforms:
        st.info("Select at least one platform.")
        return
    long_df = pc.collect(dm, include_algo=include_algo,
                         min_score=SCORE_WARN if only_reliable else -99, platforms=platforms)
    stats, ranking = pc.summarize(long_df, platforms)
    if stats.empty:
        st.info("No data for this selection.")
        return

    tabs = st.tabs(["Scorecard", "Parameter Detail", "Values Used"])

    with tabs[0]:
        st.subheader("Who leads in what")
        wins = {p: [] for p in platforms}
        for name, order in ranking.items():
            if len(order) > 1:
                wins[order[0]].append(name)
        cols = st.columns(len(platforms))
        compared = sum(1 for o in ranking.values() if len(o) > 1)
        for col, p in zip(cols, platforms):
            col.metric(PLATFORM_SHORT[p], f"{len(wins[p])} / {compared}",
                       help="Number of parameters (with at least two platforms that have data) "
                            "in which this platform has the best mean.")
            col.caption(", ".join(wins[p]) or "—")

        st.markdown("**Scorecard** — mean value (number of papers); 🥇 = best mean. "
                    "Parameters where only one platform has data are not ranked.")
        rows = []
        for name, order in ranking.items():
            unit = pc.PARAMS[name][2]
            higher = pc.PARAMS[name][3]
            row = {'Parameter': name, 'Better': 'higher' if higher else 'lower'}
            sub = stats[stats['Parameter'] == name].set_index('Platform')
            for p in platforms:
                if p in sub.index:
                    mark = '🥇 ' if (p == order[0] and len(order) > 1) else ''
                    row[PLATFORM_SHORT[p]] = f"{mark}{_rank_fmt(sub.loc[p, 'Mean'], unit)} ({sub.loc[p, 'N']})"
                else:
                    row[PLATFORM_SHORT[p]] = '—'
            row['Leader (by mean)'] = PLATFORM_SHORT[order[0]] if len(order) > 1 else 'not ranked'
            thin = [PLATFORM_SHORT[p] for p in order if sub.loc[p, 'N'] < 3]
            row['Based on < 3 papers'] = ', '.join(thin) or ''
            rows.append(row)
        st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
        st.caption("How to read it: the mean summarises everything reported for a platform, old "
                   "and new papers alike. A platform with few papers (last column) can lead or "
                   "trail by chance. Times are compared in µs; T₂ variants are separate parameters "
                   "because they are measured differently.")

    with tabs[1]:
        names = list(ranking)
        name = st.selectbox("Parameter", names, key='rk_param')
        unit, higher = pc.PARAMS[name][2], pc.PARAMS[name][3]
        sub = stats[stats['Parameter'] == name].sort_values('Rank')
        pts = long_df[long_df['Parameter'] == name]
        log_y = unit == 'µs'

        fig = go.Figure()
        for _, s in sub.iterrows():
            p = s['Platform']
            fig.add_trace(go.Bar(x=[PLATFORM_SHORT[p]], y=[s['Mean']], marker_color=PLATFORM_COLORS[p],
                                 opacity=0.55, name=PLATFORM_SHORT[p], showlegend=False,
                                 hovertemplate=f"{PLATFORM_SHORT[p]} mean: {_rank_fmt(s['Mean'], unit)}"
                                               "<extra></extra>"))
            pp = pts[pts['Platform'] == p]
            fig.add_trace(go.Scatter(
                x=[PLATFORM_SHORT[p]] * len(pp), y=pp['Value'], mode='markers', showlegend=False,
                marker=dict(color=PLATFORM_COLORS[p], size=9, line=dict(color='black', width=0.7)),
                customdata=[f"{_short(t, 60)} ({y})" for t, y in zip(pp['Paper'], pp['Year'])],
                hovertemplate="%{customdata}<br>%{y:.4g} " + unit + "<extra></extra>"))
        ylab = f"{name} ({unit})"
        if log_y:
            log_axis(fig, 'y', list(pts['Value']), ylab + ' — log scale')
        else:
            linear_axis(fig, 'y', ylab)
        fig.update_layout(height=420, margin=dict(l=10, r=10, t=30, b=40), barmode='overlay',
                          title=f"{name}: bar = mean, dots = individual papers "
                                f"({'higher' if higher else 'lower'} is better)")
        st.plotly_chart(fig, use_container_width=True)

        tbl = pd.DataFrame([{
            'Rank': int(s['Rank']), 'Platform': s['Platform'], 'Mean': _rank_fmt(s['Mean'], unit),
            'Median': _rank_fmt(s['Median'], unit), 'Best': _rank_fmt(s['Best'], unit),
            'Best — paper': s['Best paper'], 'Best — year': s['Best year'] or '',
            'Papers': int(s['N']), 'Most recent year': s['Latest year'] or ''}
            for _, s in sub.iterrows()])
        st.dataframe(tbl, use_container_width=True, hide_index=True)
        if len(sub) > 1:
            by_median = sub.sort_values('Median', ascending=not higher)['Platform'].iloc[0]
            by_best = sub.sort_values('Best', ascending=not higher)['Platform'].iloc[0]
            leader = sub.iloc[0]['Platform']
            note = f"**Leader by mean: {PLATFORM_SHORT[leader]}.**"
            if by_median != leader or by_best != leader:
                note += (f" Note: by median the leader is {PLATFORM_SHORT[by_median]}, and the "
                         f"single best value is from {PLATFORM_SHORT[by_best]} — the ranking depends "
                         "on how the values are summarised.")
            st.markdown(note)

        st.markdown("**When — values over time**")
        fig2 = go.Figure()
        for p in sub['Platform']:
            pp = pts[(pts['Platform'] == p) & pts['Year'].notna()].sort_values('Year')
            fig2.add_trace(go.Scatter(
                x=pp['Year'], y=pp['Value'], mode='markers', name=PLATFORM_SHORT[p],
                marker=dict(color=PLATFORM_COLORS[p], size=10, line=dict(color='black', width=0.7)),
                customdata=[_short(t, 60) for t in pp['Paper']],
                hovertemplate="%{customdata}<br>%{x}: %{y:.4g} " + unit + "<extra></extra>"))
        year_axis(fig2, 'x', list(pts['Year'].dropna()))
        if log_y:
            log_axis(fig2, 'y', list(pts['Value']), ylab + ' — log scale')
        else:
            linear_axis(fig2, 'y', ylab)
        fig2.update_layout(height=380, margin=dict(l=10, r=10, t=10, b=40),
                           legend=dict(orientation='h', y=-0.25))
        st.plotly_chart(fig2, use_container_width=True)

    with tabs[2]:
        st.markdown("Every value used in the ranking (one per paper per parameter).")
        show = long_df.copy()
        show['Value'] = [_rank_fmt(v, pc.PARAMS[n][2]) for v, n in zip(show['Value'], show['Parameter'])]
        st.dataframe(show.sort_values(['Parameter', 'Platform']), use_container_width=True,
                     hide_index=True)


# ─── Main ─────────────────────────────────────────────────────────────────────

def main():
    st.sidebar.title("⚛️ Quantum Hardware Dashboard")
    st.sidebar.caption("Web version — shared database, read by every visitor")
    page = st.sidebar.radio("Go to", [
        "Overview", "Parameter Explorer", "Technology Comparison",
        "Roadmap Over Time", "Trade-off / Benchmark", "Algorithms & Noise",
        "Platform Ranking", "Digital Twin (Shor)", "Add Paper (PDF)",
    ])
    if st.sidebar.button("↺ Refresh data"):
        get_dm.clear()

    dm = get_dm()

    pages = {
        "Overview": page_overview,
        "Parameter Explorer": page_explorer,
        "Technology Comparison": page_comparison,
        "Roadmap Over Time": page_roadmap,
        "Trade-off / Benchmark": page_tradeoff,
        "Algorithms & Noise": page_algorithms,
        "Platform Ranking": page_ranking,
        "Digital Twin (Shor)": page_digital_twin,
        "Add Paper (PDF)": page_add_paper,
    }
    pages[page](dm)


if __name__ == "__main__":
    main()
