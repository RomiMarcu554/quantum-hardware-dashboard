"""
lib_data.py — Data loading & parsing layer for the Quantum Hardware Web Dashboard.

This module is completely self-contained and uses only RELATIVE paths
(relative to this file's own folder). It never reads or writes anything
outside the `web_dashboard_version/` folder, and never touches the
original project's Excel files in `Final/` or `Anat/`.
"""

import os
import re
from pathlib import Path

import numpy as np
import pandas as pd

# ─── Paths (all relative to this file — no machine-specific paths) ───────────

BASE_DIR = Path(__file__).resolve().parent
# Support Excel files in a data/ subfolder OR directly in the same folder as this file
DATA_DIR = BASE_DIR / "data" if (BASE_DIR / "data").is_dir() else BASE_DIR
PENDING_DIR = BASE_DIR / "pending_review"
PROCESSED_DIR = PENDING_DIR / "processed"
UPLOAD_DIR = BASE_DIR / "uploaded_pdfs"
INSTRUCTIONS_PATH = BASE_DIR / "quantum_eval_instructions.md"
ALGO_INSTRUCTIONS_PATH = BASE_DIR / "quantum_algo_eval_instructions.md"

PLATFORMS = ['Superconducting Circuits', 'Trapped Ions', 'Neutral Atoms', 'Photonics']
FILE_MAP = {p: DATA_DIR / f"{p}.xlsx" for p in PLATFORMS}

# The Algorithms & Noise database (second skill, ALGONOISE) lives in its own file,
# separate from the four hardware databases, so nothing here changes what the
# hardware pages read.
ALGO_FILE = DATA_DIR / "Algorithms & Noise.xlsx"
ALGORITHMS = ['Shor', 'QAOA', 'VQE', 'Grover', 'QPE']
NO_ALGORITHM = 'No approved algorithm'
ALGO_PLATFORMS = PLATFORMS + ['Generic']
DATA_TYPES = ['Experimental', 'Theoretical estimate', 'Simulation']

# Algorithms & Noise columns, by group
ALGO_HW_COLS = ['T₁', 'T₂* (Ramsey)', 'T₂ (Hahn Echo)', 'T₂ (CPMG)',
                'Single-Qubit Gate Fidelity', 'Single-Qubit Gate Time',
                'Two-Qubit Gate Fidelity', 'Two-Qubit Gate Time',
                'Readout Fidelity', 'Readout Time', 'Transport Time']
ALGO_PHOTONIC_COLS = ['Photon Loss', 'HOM Visibility', 'Detector Efficiency']
ALGO_QUBIT_COLS = ['Physical Qubit Count', 'Logical Qubits Required', 'Physical Qubits Required']
ALGO_RESOURCE_COLS = ['Algorithm', 'Problem Size', 'Logical Qubits Required',
                      'Physical Qubits Required', 'Runtime']
# Display unit of every noise column (times are compared in µs, like the hardware pages)
ALGO_NOISE_UNITS = {c: ('%' if ('Fidelity' in c) else 'µs') for c in ALGO_HW_COLS}
# Same quantity under a different header in the hardware databases (Photonics.xlsx).
# Photon Loss is NOT mapped: the hardware DB has a loss *rate*, a different quantity.
HW_COLUMN_FOR = {'HOM Visibility': 'Photon Indistinguishability (HOM Visibility)'}
ALGO_NOISE_UNITS.update({'Photon Loss': 'dB', 'HOM Visibility': '%', 'Detector Efficiency': '%'})

# Skill that produced a pending-review JSON (files without a "skill" key come
# from the original hardware skill).
SKILL_HARDWARE = 'quantum-eval'
SKILL_ALGO = 'quantum-algo-eval'

# The four reliability flags — identical for both skills.
FLAG_INFO = [
    ('F1', -4, 'Undemonstrated scalability claim',
     'The paper claims this result will hold at a larger qubit/photon count or in a '
     'different architecture, without demonstrating it in the paper.'),
    ('F2', -3, 'Raw vs. corrected unclear',
     'Fidelity value: the paper does not say whether it is raw or corrected '
     '(e.g. SPAM-corrected), or gives only a corrected value.'),
    ('F3', -2, 'Design parameter, not a fitted one',
     'The value was chosen/programmed by the experimenter (e.g. a pulse length), '
     'not extracted from a fit to measured data.'),
    ('F4', -1, 'Incidental mention',
     'The value appears only as background context; characterizing it is not a '
     'goal of the paper.'),
]

PLATFORM_COLORS = {
    'Superconducting Circuits': '#2196F3',
    'Trapped Ions': '#E53935',
    'Neutral Atoms': '#43A047',
    'Photonics': '#8E24AA',
}
PLATFORM_SHORT = {
    'Superconducting Circuits': 'SC Qubits',
    'Trapped Ions': 'Trapped Ions',
    'Neutral Atoms': 'Neutral Atoms',
    'Photonics': 'Photonics',
}

PARAM_GROUPS = {
    'Coherence Times': {
        'T₁': ('µs', True),
        'T₂* (Ramsey)': ('µs', True),
        'T₂ (Hahn Echo)': ('µs', True),
        'T₂ (CPMG)': ('µs', True),
    },
    'Gate Fidelities': {
        'Single-Qubit Gate Fidelity': ('%', True),
        'Two-Qubit Gate Fidelity': ('%', True),
        'Readout Fidelity': ('%', True),
    },
    'Gate Speeds': {
        'Single-Qubit Gate Time': ('µs', False),
        'Two-Qubit Gate Time': ('µs', False),
        'Readout Time': ('µs', False),
        'Transport Time': ('µs', False),
    },
}

SCORE_WARN = 5


def ensure_dirs():
    for d in (DATA_DIR, PENDING_DIR, PROCESSED_DIR, UPLOAD_DIR):
        d.mkdir(parents=True, exist_ok=True)


# ─── Parsing ──────────────────────────────────────────────────────────────────

def parse_cell(cell_str):
    """Returns (value_float, unit_str_or_None, total_score_int) or None."""
    if not cell_str or not isinstance(cell_str, str):
        return None
    s = cell_str.strip()
    flag_it = list(re.finditer(r'\((-?\d+),\s*(-?\d+),\s*(-?\d+),\s*(-?\d+),\s*(-?\d+)\)', s))
    if not flag_it:
        return None
    total = int(flag_it[-1].group(5))
    s_num = s.lstrip('~<>≈').strip()
    nm = re.match(r'(\d+\.?\d*)', s_num)
    if not nm:
        return None
    try:
        value = float(nm.group(1))
    except ValueError:
        return None
    um = re.search(r'\b(ns|µs|ms|(?<!\w)s(?!\w)|%)\b', s[:100])
    unit = um.group(1) if um else None
    return value, unit, total


def to_us(value, unit):
    if unit is None:
        return value
    conv = {'ns': 1e-3, 'µs': 1.0, 'ms': 1e3, 's': 1e6}
    return value * conv.get(unit, 1.0)


def extract_numeric(cell, as_unit=None):
    p = parse_cell(str(cell) if cell is not None else '')
    if p is None:
        return None
    value, unit, _ = p
    if as_unit == 'µs':
        return to_us(value, unit)
    if as_unit == '%':
        if unit == '%':
            return value
        if unit is None and value <= 1.0:
            return value * 100
        return value
    if as_unit == 'fraction':
        if unit == '%' or value > 1.0:
            return value / 100.0
        return value
    if as_unit == 'hz':
        us = to_us(value, unit)
        return 1e6 / us if us and us != 0 else None
    return value


def get_score(cell):
    p = parse_cell(str(cell) if cell is not None else '')
    if p:
        return p[2]
    # Scored cells that start with a label (e.g. "State fidelity: 0.87 (…)")
    f = parse_flags(str(cell) if cell is not None else '')
    return f[4] if f else None


def parse_flags(cell):
    """Returns (F1, F2, F3, F4, total) from a scored cell, or None."""
    if not cell or not isinstance(cell, str):
        return None
    m = list(re.finditer(r'\((-?\d+),\s*(-?\d+),\s*(-?\d+),\s*(-?\d+),\s*(-?\d+)\)', cell))
    if not m:
        return None
    return tuple(int(m[-1].group(i)) for i in range(1, 6))


def explain_flags(cell):
    """Plain-language list of the deductions in a scored cell.
    Returns [] for a full score, None if the cell is not scored."""
    f = parse_flags(cell)
    if f is None:
        return None
    reasons = [f"{code} ({f[i]:+d}): {title}"
               for i, (code, _, title, _) in enumerate(FLAG_INFO) if f[i] != 0]
    if '[protocol inferred]' in cell:
        reasons.append('Note: measurement protocol inferred from a figure')
    return reasons


def deductions_text(cell):
    reasons = explain_flags(cell)
    if reasons is None:
        return ''
    return '; '.join(reasons) if reasons else 'No deductions'


def first_number(cell):
    """First number in a plain-text cell (e.g. Qubit Count '5 (used in algorithm)')."""
    if cell is None:
        return None
    m = re.search(r'\d+\.?\d*', str(cell))
    return float(m.group(0)) if m else None


# ─── Algorithms & Noise helpers ───────────────────────────────────────────────

def norm_title(title):
    """Key that identifies one paper across all databases (case, quotes, spaces
    and punctuation ignored), so a paper stored in several rows or files is
    counted and shown as ONE paper."""
    if title is None or (isinstance(title, float) and np.isnan(title)):
        return ''
    s = str(title).lower().replace('’', "'").replace('‘', "'")
    return re.sub(r'[^a-z0-9]', '', s)


def is_empty(v):
    return v is None or (isinstance(v, float) and np.isnan(v)) or str(v).strip() == ''


def parse_plain(cell):
    """Number + unit from any cell, scored or not: '25 µs' → (25.0, 'µs'),
    '~12 hours' → (12.0, 'hours'), '99.5 ± 0.1% (0,0,0,0,10)' → (99.5, '%')."""
    if is_empty(cell):
        return None
    s = re.sub(r'\((-?\d+),\s*(-?\d+),\s*(-?\d+),\s*(-?\d+),\s*(-?\d+)\)', '', str(cell)).strip()
    s = s.lstrip('~<>≈').strip()
    m = re.match(r'(\d+\.?\d*(?:[eE][+-]?\d+)?)\s*(?:±\s*\d+\.?\d*)?\s*(.*)$', s)
    if not m:
        return None
    rest = m.group(2).strip()
    unit = rest.split()[0] if rest else None
    return float(m.group(1)), unit


def noise_value(cell, display_unit):
    """Numeric value of a noise cell in the column's display unit (µs / % / dB)."""
    p = parse_plain(cell)
    if p is None:
        return None
    v, unit = p
    if display_unit == 'µs':
        conv = {'ns': 1e-3, 'µs': 1.0, 'us': 1.0, 'ms': 1e3, 's': 1e6}
        return v * conv[unit] if unit in conv else None
    if display_unit == '%':
        return v if unit == '%' else (v * 100 if v <= 1.0 else v)
    return v


RUNTIME_TO_HOURS = {'µs': 1 / 3.6e9, 'us': 1 / 3.6e9, 'ms': 1 / 3.6e6, 's': 1 / 3600,
                    'hours': 1.0, 'hour': 1.0, 'days': 24.0, 'day': 24.0,
                    'years': 8766.0, 'year': 8766.0}


def runtime_hours(cell):
    """Runtime cell → hours, only so different papers share one chart axis
    (the database keeps the paper's own unit)."""
    p = parse_plain(cell)
    if p is None or p[1] not in RUNTIME_TO_HOURS:
        return None
    return p[0] * RUNTIME_TO_HOURS[p[1]]


def int_text(v):
    """Qubit-count cells are read by Excel as floats (49.0) — show them as 49."""
    if is_empty(v):
        return ''
    try:
        f = float(v)
        return str(int(f)) if f.is_integer() else str(v)
    except (TypeError, ValueError):
        return str(v)


def int_value(v):
    if is_empty(v):
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return first_number(v)


# Exact state-vector simulation of n qubits needs 2^n complex amplitudes
# (16 bytes each): ~18 PB at n = 50, beyond the largest supercomputers.
EXACT_SIM_LIMIT = 50


def exact_simulation_status(qubits):
    if qubits is None:
        return ''
    if qubits <= EXACT_SIM_LIMIT:
        return f'Classically simulable (≤ {EXACT_SIM_LIMIT} qubits)'
    return f'Beyond exact simulation (> {EXACT_SIM_LIMIT} qubits)'


def algorithm_group(name):
    s = '' if is_empty(name) else str(name).strip()
    return s if s in ALGORITHMS else NO_ALGORITHM


def format_authors_short(authors_str):
    if not authors_str:
        return 'Unknown'
    s = authors_str.replace(' and ', ', ').replace(' & ', ', ')
    parts = [p.strip() for p in s.split(',') if p.strip()]
    if not parts:
        return 'Unknown'
    if len(parts) == 1:
        return parts[0]
    return f"{parts[0]} … {parts[-1]}"


# ─── Data Manager ─────────────────────────────────────────────────────────────

class DataManager:
    def __init__(self):
        ensure_dirs()
        self.dfs = {}
        self.reload()

    def reload(self):
        self.dfs = {}
        self.algo_df = pd.DataFrame()
        if ALGO_FILE.exists():
            try:
                df = pd.read_excel(ALGO_FILE, engine='openpyxl')
                df.columns = [str(c).replace('\n', ' ').strip() for c in df.columns]
                df = df.dropna(how='all').reset_index(drop=True)
                if 'Paper Title' in df.columns:
                    df = df[df['Paper Title'].apply(lambda t: not is_empty(t))]
                    df['Paper Key'] = df['Paper Title'].apply(norm_title)
                self.algo_df = df.reset_index(drop=True)
            except Exception as e:
                print(f"Error loading algorithm database: {e}")
        for platform in PLATFORMS:
            path = FILE_MAP[platform]
            if path.exists():
                try:
                    df = pd.read_excel(path, engine='openpyxl')
                    df.columns = [str(c).replace('\n', ' ').strip() for c in df.columns]
                    df['Platform'] = platform
                    self.dfs[platform] = df
                except Exception as e:
                    print(f"Error loading {platform}: {e}")
                    self.dfs[platform] = pd.DataFrame()
            else:
                self.dfs[platform] = pd.DataFrame()

    def combined(self, platforms=None):
        sel = platforms or PLATFORMS
        frames = [self.dfs[p] for p in sel if p in self.dfs and not self.dfs[p].empty]
        return pd.concat(frames, ignore_index=True, sort=False) if frames else pd.DataFrame()

    def param_cols(self, platform=None):
        meta = {'Paper Title', 'Authors', 'Research Group / Institution',
                'Journal', 'Year', 'URL', 'Platform'}
        if platform:
            df = self.dfs.get(platform, pd.DataFrame())
            return [c for c in df.columns if c not in meta]
        all_cols, seen = [], set()
        for df in self.dfs.values():
            for c in df.columns:
                if c not in meta and c not in seen:
                    all_cols.append(c)
                    seen.add(c)
        return all_cols

    def match_col(self, df, name):
        for c in df.columns:
            if name.lower() in c.lower():
                return c
        return None

    # ── One paper = one entry, across all five databases ─────────────────────
    def hardware_rows_by_key(self):
        """Paper Key → (platform, row) for every paper in the 4 hardware databases."""
        out = {}
        for p in PLATFORMS:
            df = self.dfs.get(p, pd.DataFrame())
            if df.empty or 'Paper Title' not in df.columns:
                continue
            for _, row in df.iterrows():
                k = norm_title(row.get('Paper Title'))
                if k and k not in out:
                    out[k] = (p, row)
        return out

    def algo_merged(self):
        """Algorithms & Noise rows, with the hardware values of a paper that is
        also in a hardware database filled in from there (read-only, linked mode).
        Adds 'Hardware DB' (platform of the linked hardware row, or '') and
        'Value Source' (column → 'linked' for values taken from the hardware DB)."""
        df = self.algo_df.copy()
        if df.empty:
            return df
        for c in ALGO_HW_COLS + ALGO_PHOTONIC_COLS:
            if c in df.columns:
                df[c] = df[c].astype(object)
        hw = self.hardware_rows_by_key()
        linked_col, sources = [], []
        for i, row in df.iterrows():
            src = {}
            match = hw.get(row.get('Paper Key', ''))
            linked_col.append(match[0] if match else '')
            if match and str(row.get('Data Type', '')).strip() == 'Experimental':
                hw_platform, hw_row = match
                hw_df = self.dfs[hw_platform]
                for c in ALGO_HW_COLS + ALGO_PHOTONIC_COLS:
                    if c in df.columns and not is_empty(row.get(c)):
                        continue
                    hc = HW_COLUMN_FOR.get(c, c)
                    hc = hc if hc in hw_df.columns else None
                    if hc and not is_empty(hw_row.get(hc)):
                        df.at[i, c] = hw_row.get(hc)
                        src[c] = f"linked from {hw_platform}.xlsx"
            sources.append(src)
        df['Hardware DB'] = linked_col
        df['Value Source'] = sources
        return df

    def all_papers(self):
        """One record per paper (by Paper Key) across the hardware databases and
        Algorithms & Noise: title, year, institution, platforms, and where it is stored."""
        papers = {}

        def add(row, platform, where):
            k = norm_title(row.get('Paper Title'))
            if not k:
                return
            rec = papers.setdefault(k, {'Paper Title': row.get('Paper Title'), 'Year': None,
                                        'Institution': None, 'Platforms': set(),
                                        'Stored in': set()})
            if rec['Year'] is None and not is_empty(row.get('Year')):
                rec['Year'] = row.get('Year')
            inst = row.get('Research Group / Institution')
            if rec['Institution'] is None and not is_empty(inst):
                rec['Institution'] = inst
            if platform:
                rec['Platforms'].add(platform)
            rec['Stored in'].add(where)

        for p in PLATFORMS:
            df = self.dfs.get(p, pd.DataFrame())
            for _, row in (df.iterrows() if not df.empty else []):
                add(row, p, f"{p} hardware DB")
        if not self.algo_df.empty:
            for _, row in self.algo_df.iterrows():
                add(row, row.get('Platform'), 'Algorithms & Noise')
        return papers

    def stat_cards(self):
        papers = self.all_papers()
        if not papers:
            return {'# Papers': 0, '# Platforms': 0, '# Research Groups': 0, 'Year Range': 'N/A'}
        groups = {r['Institution'] for r in papers.values() if r['Institution']}
        years = []
        for r in papers.values():
            try:
                years.append(int(r['Year']))
            except (TypeError, ValueError):
                pass
        yr = f"{min(years)}–{max(years)}" if years else 'N/A'
        plats = set()
        for r in papers.values():
            plats.update(p for p in r['Platforms'] if p in PLATFORMS)
        return {
            '# Papers': len(papers),
            '# Platforms': len(plats),
            '# Research Groups': len(groups),
            'Year Range': yr,
        }

    def _best_in_col(self, df, col_kw, unit, highest):
        col = self.match_col(df, col_kw)
        if not col:
            return None
        vals = []
        for idx, row in df.iterrows():
            v = extract_numeric(row.get(col), as_unit=unit)
            if v is not None:
                vals.append((v, idx))
        if not vals:
            return None
        best_v, best_idx = (max if highest else min)(vals)
        row = df.loc[best_idx]
        return {'value': best_v, 'platform': row.get('Platform', ''),
                'paper': str(row.get('Paper Title', '')), 'year': row.get('Year', '')}

    def best_values_by_platform(self):
        specs = [
            ('Best T₁', 'T₁', 'µs', True, 'µs'),
            ('Best 2Q Gate Fidelity', 'Two-Qubit Gate Fidelity', '%', True, '%'),
            ('Best Readout Fidelity', 'Readout Fidelity', '%', True, '%'),
            ('Shortest 1Q Gate Time', 'Single-Qubit Gate Time', 'µs', False, 'µs'),
        ]
        result = {}
        for label, col_kw, unit, highest, disp_unit in specs:
            result[label] = {'disp_unit': disp_unit}
            for p in PLATFORMS:
                df = self.dfs.get(p, pd.DataFrame())
                if df.empty:
                    continue
                info = self._best_in_col(df, col_kw, unit, highest)
                if info:
                    info['disp_unit'] = disp_unit
                    result[label][p] = info
        return result

    def low_score_entries(self, platforms=None):
        target = platforms if platforms else list(self.dfs.keys())
        out = []
        meta = {'Paper Title', 'Authors', 'Research Group / Institution', 'Journal', 'Year', 'URL', 'Platform'}
        for platform in target:
            df = self.dfs.get(platform, pd.DataFrame())
            if df.empty:
                continue
            for _, row in df.iterrows():
                for col in df.columns:
                    if col in meta:
                        continue
                    sc = get_score(row.get(col))
                    if sc is not None and sc < SCORE_WARN:
                        out.append({
                            'platform': platform,
                            'paper': str(row.get('Paper Title', ''))[:80],
                            'parameter': col,
                            'score': sc,
                            'deducted for': deductions_text(row.get(col)),
                            'url': str(row.get('URL', '')),
                        })
        return out

    def get_param_values(self, platforms, col_kw, unit):
        result = {}
        for p in platforms:
            df = self.dfs.get(p, pd.DataFrame())
            if df.empty:
                result[p] = []
                continue
            col = self.match_col(df, col_kw)
            if not col:
                result[p] = []
                continue
            result[p] = [v for v in (extract_numeric(c, as_unit=unit) for c in df[col]) if v is not None]
        return result

    def get_timeseries(self, platforms, col_kw, unit):
        rows = []
        for p in platforms:
            df = self.dfs.get(p, pd.DataFrame())
            if df.empty or 'Year' not in df.columns:
                continue
            col = self.match_col(df, col_kw)
            if not col:
                continue
            for _, row in df.iterrows():
                v = extract_numeric(row.get(col), as_unit=unit)
                y = row.get('Year')
                if v is not None and y is not None:
                    try:
                        rows.append({
                            'year': int(y), 'value': v, 'platform': p,
                            'paper': str(row.get('Paper Title', '') or ''),
                            'authors': str(row.get('Authors', '') or ''),
                            'journal': str(row.get('Journal', '') or ''),
                        })
                    except Exception:
                        pass
        return rows

    def get_scatter_xy(self, platforms, xcol_kw, ycol_kw, xunit, yunit):
        rows = []
        for p in platforms:
            df = self.dfs.get(p, pd.DataFrame())
            if df.empty:
                continue
            xc = self.match_col(df, xcol_kw)
            yc = self.match_col(df, ycol_kw)
            if not xc or not yc:
                continue
            for _, row in df.iterrows():
                x = extract_numeric(row.get(xc), as_unit=xunit)
                y = extract_numeric(row.get(yc), as_unit=yunit)
                if x is not None and y is not None:
                    rows.append({
                        'x': x, 'y': y, 'platform': p,
                        'paper': str(row.get('Paper Title', '') or ''),
                    })
        return rows
