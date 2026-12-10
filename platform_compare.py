"""
Platform ranking — which platform is better, and in what.

For every parameter in the databases, every platform gets the MEAN of its reported values
(user decision, 2026-12-10), and the platforms are ranked by that mean in the parameter's
"better" direction (higher fidelity / coherence / efficiency, shorter time, fewer losses).
Median, best value (paper and year) and the number of papers are shown next to it.

Values come only from the databases: the four hardware databases and, optionally, the
Experimental rows of Algorithms & Noise (values measured on the device during an
algorithm run). One value per paper per parameter (the hardware database wins when a
paper is in both). Only the first number of a cell is used.
"""

import numpy as np
import pandas as pd

from lib_data import PLATFORMS, SCORE_WARN, extract_numeric, get_score, int_value, is_empty, norm_title

#  name: (hardware DB column, Algorithms & Noise column, unit, higher_is_better, group, kind)
#  kind: 'fid' = fidelity-like % (50–100), 'eff' = efficiency % (0–100), 'time' = µs
PARAMS = {
    'T₁': ('T₁', 'T₁', 'µs', True, 'Coherence', 'time'),
    'T₂* (Ramsey)': ('T₂* (Ramsey)', 'T₂* (Ramsey)', 'µs', True, 'Coherence', 'time'),
    'T₂ (Hahn Echo)': ('T₂ (Hahn Echo)', 'T₂ (Hahn Echo)', 'µs', True, 'Coherence', 'time'),
    'T₂ (CPMG)': ('T₂ (CPMG)', 'T₂ (CPMG)', 'µs', True, 'Coherence', 'time'),
    'Single-Qubit Gate Fidelity': ('Single-Qubit Gate Fidelity', 'Single-Qubit Gate Fidelity',
                                   '%', True, 'Fidelity', 'fid'),
    'Two-Qubit Gate Fidelity': ('Two-Qubit Gate Fidelity', 'Two-Qubit Gate Fidelity',
                                '%', True, 'Fidelity', 'fid'),
    'Readout Fidelity': ('Readout Fidelity', 'Readout Fidelity', '%', True, 'Fidelity', 'fid'),
    'Single-Qubit Gate Time': ('Single-Qubit Gate Time', 'Single-Qubit Gate Time',
                               'µs', False, 'Speed', 'time'),
    'Two-Qubit Gate Time': ('Two-Qubit Gate Time', 'Two-Qubit Gate Time', 'µs', False, 'Speed', 'time'),
    'Readout Time': ('Readout Time', 'Readout Time', 'µs', False, 'Speed', 'time'),
    'Transport Time': ('Transport Time', 'Transport Time', 'µs', False, 'Speed', 'time'),
    'HOM Visibility (photon indistinguishability)': (
        'Photon Indistinguishability (HOM Visibility)', 'HOM Visibility', '%', True, 'Photonic', 'fid'),
    'Detector Efficiency': ('Detector Efficiency', 'Detector Efficiency', '%', True, 'Photonic', 'eff'),
    'Coupling / Collection Efficiency': ('Coupling / Collection Efficiency', None, '%', True,
                                         'Photonic', 'eff'),
}


def cell_value(cell, unit, kind):
    if is_empty(cell):
        return None
    v = extract_numeric(cell, as_unit=unit)
    if v is None:
        return None
    if kind in ('fid', 'eff'):
        if v <= 1.0:
            v *= 100.0
        lo = 50.0 if kind == 'fid' else 0.0
        return v if lo <= v < 100.0 + (1e-9 if kind == 'eff' else 0) else None
    return v if v > 0 else None


def collect(dm, include_algo=True, min_score=SCORE_WARN, platforms=None):
    """Long table: one row per (platform, parameter, paper) with value, year, score, source."""
    platforms = platforms or PLATFORMS
    rows, seen = [], set()
    sources = [(p, dm.dfs.get(p, pd.DataFrame()), 0) for p in platforms]
    if include_algo and not dm.algo_df.empty and 'Data Type' in dm.algo_df.columns:
        a = dm.algo_df[dm.algo_df['Data Type'] == 'Experimental']
        sources += [(p, a[a['Platform'] == p], 1) for p in platforms]
    for platform, df, which in sources:
        if df is None or df.empty:
            continue
        for name, (hw_col, algo_col, unit, _, _, kind) in PARAMS.items():
            col = hw_col if which == 0 else algo_col
            if not col or col not in df.columns:
                continue
            for _, row in df.iterrows():
                cell = row.get(col)
                v = cell_value(cell, unit, kind)
                if v is None:
                    continue
                score = get_score(cell)
                if score is None or score < min_score:
                    continue
                key = (platform, name, norm_title(row.get('Paper Title')))
                if key in seen:
                    continue
                seen.add(key)
                y = int_value(row.get('Year'))
                rows.append({'Platform': platform, 'Parameter': name, 'Value': v,
                             'Paper': str(row.get('Paper Title', '')), 'Year': int(y) if y else None,
                             'Score': score,
                             'Source': f'{platform}.xlsx' if which == 0 else 'Algorithms & Noise.xlsx'})
    return pd.DataFrame(rows)


def summarize(long_df, platforms=None):
    """Per parameter and platform: mean, median, best, n; and the ranking by mean."""
    platforms = platforms or PLATFORMS
    out = []
    if long_df.empty:
        return pd.DataFrame(), {}
    ranking = {}
    for name, (_, _, unit, higher, group, _) in PARAMS.items():
        sub = long_df[long_df['Parameter'] == name]
        stats = []
        for p in platforms:
            v = sub[sub['Platform'] == p]
            if v.empty:
                continue
            best_i = v['Value'].idxmax() if higher else v['Value'].idxmin()
            stats.append({'Parameter': name, 'Group': group, 'Unit': unit, 'Higher is better': higher,
                          'Platform': p, 'Mean': float(v['Value'].mean()),
                          'Median': float(v['Value'].median()), 'N': len(v),
                          'Best': float(v.loc[best_i, 'Value']), 'Best paper': v.loc[best_i, 'Paper'],
                          'Best year': v.loc[best_i, 'Year'],
                          'Latest year': int(v['Year'].dropna().max()) if v['Year'].notna().any() else None})
        if not stats:
            continue
        stats.sort(key=lambda s: s['Mean'], reverse=higher)
        for rank, s in enumerate(stats, 1):
            s['Rank'] = rank
        ranking[name] = [s['Platform'] for s in stats]
        out += stats
    return pd.DataFrame(out), ranking
