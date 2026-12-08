"""
Digital Twin — Shor resource estimation (classical calculation, no quantum simulation).

The twin takes hardware parameters that were measured and published (the values in the
project's Excel databases) and runs a classical resource-estimation model for Shor's
algorithm on top of them. The parameters may come from different papers, so the device
the twin describes is a hypothetical combination of real, published values, and every
value keeps its source.

Model reference (it is a row of `Algorithms & Noise.xlsx`, Theoretical estimate):
    H. Zhou et al., "Resource Analysis of Low-Overhead Transversal Architectures for
    Reconfigurable Atom Arrays", arXiv:2505.15907 (2025). 2048-bit RSA with
    19 million qubits in 5.6 days, 1 ms QEC cycle.

Every number this file uses that is not a hardware value from the databases comes from
that paper, and the place in the paper is given next to it (REFERENCE below). Where the
model has to assume something the paper does not state, ASSUMPTIONS says so.
"""

import math

import pandas as pd

from lib_data import (SCORE_WARN, extract_numeric, get_score, is_empty, int_value,
                      norm_title)

TWIN_PLATFORM = 'Neutral Atoms'

REF_TITLE = ('Resource Analysis of Low-Overhead Transversal Architectures for '
             'Reconfigurable Atom Arrays')
REF_SHORT = 'Zhou et al. 2025'

# ─── Numbers taken from the reference paper (with the place they are stated) ──────────
REFERENCE = {
    'n_bits':          (2048,   'RSA-2048 factoring (abstract)'),
    'code_distance':   (27,     'Table II, "Code distance 27"'),
    'physical_qubits': (19e6,   'abstract: "19 million qubits in 5.6 days"'),
    'runtime_days':    (5.6,    'abstract: "19 million qubits in 5.6 days"'),
    'n_lookup_adds':   (1.07e6, 'Sec. IV.2: "around 1.07×10⁶ lookup-additions"'),
    't_lookup_s':      (0.17,   'Sec. IV.2: "each lookup takes 0.17 seconds"'),
    't_addition_s':    (0.28,   'Sec. IV.2: "each addition takes 0.28 seconds"'),
    'qec_cycle_ms':    (1.0,    'abstract: "for 1 ms QEC cycle times"'),
    'C':               (0.1,    'Eq. 2 and Sec. III.4: prefactor C = 0.1'),
    'p_thres':         (0.01,   'Sec. III.4: p_thres = 1%'),
    'p_phys':          (0.001,  'Sec. III.4: p_phys = 0.1% (uniform circuit-level noise)'),
    'alpha':           (1 / 6,  'Sec. III.4: decoding factor α ≈ 1/6'),
    'cnot_per_round':  (4,      'Sec. III.4: "each SE round has 4 CNOTs"'),
    'gate_time_us':    (1.0,    'Table I: gate time 1 µs'),
    'measure_time_us': (500.0,  'Table I: measure time 500 µs'),
    'decode_time_us':  (500.0,  'Table I: decoding time 500 µs'),
    'move_time_us':    (500.0,  'Sec. IV.2: "Moving a code patch … takes around 500 µs"'),
}


def ref(key):
    return REFERENCE[key][0]


# Derived once from the reference numbers above (shown on the site as calculation steps).
CYCLES_PER_OP = (ref('t_lookup_s') + ref('t_addition_s')) / (ref('qec_cycle_ms') * 1e-3)   # 450
QUBITS_PER_PATCH_REF = 2 * ref('code_distance') ** 2 - 1                                     # 1457
PATCHES_REF = ref('physical_qubits') / QUBITS_PER_PATCH_REF                                  # ≈ 13,040

ASSUMPTIONS = [
    ('Code', 'Rotated surface code; one code block = d² data + (d²−1) ancilla atoms = 2d²−1 '
             'atoms (paper Sec. II.3).'),
    ('Logical error per patch per QEC round',
     'p_L = 2C · ((α+1)·p / p_thres)^((d+1)/2) — the paper\'s Eq. 4 with one transversal '
     'CNOT per syndrome-extraction round (x = 1), which the paper uses (Sec. IV.2).'),
    ('Threshold', 'Effective threshold with one CNOT per round: p_thres/(α+1) = 0.86% '
                  '(paper Eq. 5 and Fig. 6, "p_th, 1 round = 0.86%"). If p is not below it, '
                  'error correction cannot help and the configuration is infeasible.'),
    ('Physical error rate p', 'Taken from the database as 1 − (two-qubit gate fidelity), the '
                              'paper\'s "characteristic physical error rate" (uniform noise model). '
                              'Optional, more conservative: the larger of the two-qubit gate error '
                              'and the readout error.'),
    ('Code distance d', 'Smallest odd d for which the expected number of logical errors over the '
                        'whole run (p_L × patches × QEC rounds) is at most the error budget ε. '
                        'MODEL ASSUMPTION — the paper does not state its total error budget; the '
                        'default ε = 10% is the 90% total success probability used by Cain et al. '
                        '2026 (also in the database).'),
    ('QEC cycle time', 't_cycle = 4·t_2Q + t_transport + max(t_readout, t_decode): the 4 CNOT layers '
                       'of one round, the atom move, and measurement (the next round waits for the '
                       'slower of readout and decoding). With the paper\'s Table I values this gives '
                       '1.004 ms ≈ the paper\'s 1 ms cycle. MODEL ASSUMPTION about how the parts add up.'),
    ('Runtime', 'Runtime = (number of lookup-additions) × 450 QEC cycles × t_cycle. 450 cycles = '
                '(0.17 s + 0.28 s) / 1 ms, from the paper. The number of QEC cycles per operation does '
                'not depend on d, because transversal gates need O(1) rounds per gate (paper Sec. II.4).'),
    ('Problem size n ≠ 2048', 'EXTRAPOLATION — the paper gives one size only. Number of operations '
                              'is scaled as (n/2048)³ (Shor is O(n³), paper Sec. III.2); number of '
                              'logical patches as n/2048 (registers of n bits). Results for n far from '
                              '2048 are less reliable than at 2048.'),
    ('Not modelled', 'Idle errors / coherence time (the paper assumes 10 s coherence), atom loss, '
                     'the qubit-count vs. runtime trade-off (more qubits → more parallelism, paper '
                     'Fig. 14d is a figure only), qLDPC memory, and cost. No quantum simulation is run.'),
]

# ─── Hardware parameters the twin reads from the databases ────────────────────────────
#  key, database column, unit, higher_is_better, label
HW_PARAMS = [
    ('f2q', 'Two-Qubit Gate Fidelity', '%', True, 'Two-qubit gate fidelity'),
    ('fro', 'Readout Fidelity', '%', True, 'Readout fidelity'),
    ('t2q', 'Two-Qubit Gate Time', 'µs', False, 'Two-qubit gate time'),
    ('tro', 'Readout Time', 'µs', False, 'Readout time'),
    ('ttr', 'Transport Time', 'µs', False, 'Transport (atom move) time'),
]
HW_LABEL = {k: lab for k, _, _, _, lab in HW_PARAMS}
HW_UNIT = {k: u for k, _, u, _, _ in HW_PARAMS}

# The reference paper's own hardware assumptions (validation preset).
REF_HW = {
    'f2q': (100 * (1 - ref('p_phys')), 'uniform physical error 0.1% (Sec. III.4)'),
    'fro': (100 * (1 - ref('p_phys')), 'uniform physical error 0.1% (Sec. III.4)'),
    't2q': (ref('gate_time_us'), 'Table I: gate time 1 µs'),
    'tro': (ref('measure_time_us'), 'Table I: measure time 500 µs'),
    'ttr': (ref('move_time_us'), 'Sec. IV.2: patch move ≈ 500 µs'),
}


def hardware_candidates(dm, platform=TWIN_PLATFORM):
    """Every usable value of every twin parameter in the databases, for one platform.

    Returns {key: [candidate, …]}; a candidate is a dict with value (in the parameter's
    unit), raw cell text, paper, year, score and which database it came from. Values whose
    number cannot be read reliably (e.g. a fidelity that parses as ≥ 100%) are left out.
    """
    out = {k: [] for k, *_ in HW_PARAMS}
    frames = []
    hw = dm.dfs.get(platform, pd.DataFrame())
    if not hw.empty:
        frames.append((hw, f'{platform}.xlsx'))
    algo = dm.algo_df
    if not algo.empty and 'Platform' in algo.columns:
        sub = algo[(algo['Platform'] == platform) &
                   (algo.get('Data Type', pd.Series(dtype=object)) == 'Experimental')]
        frames.append((sub, 'Algorithms & Noise.xlsx'))
    seen = set()
    for df, db_name in frames:
        for key, col, unit, _, _ in HW_PARAMS:
            if col not in df.columns:
                continue
            for _, row in df.iterrows():
                cell = row.get(col)
                if is_empty(cell):
                    continue
                v = extract_numeric(cell, as_unit=unit)
                score = get_score(cell)
                if v is None or score is None:
                    continue
                if unit == '%' and not (50.0 <= v < 100.0):
                    continue
                if unit == 'µs' and v <= 0:
                    continue
                dedup = (key, norm_title(row.get('Paper Title')), round(v, 9))
                if dedup in seen:
                    continue
                seen.add(dedup)
                year = int_value(row.get('Year'))
                out[key].append({
                    'value': v, 'cell': str(cell), 'paper': str(row.get('Paper Title', '')),
                    'year': int(year) if year else None, 'score': score, 'db': db_name,
                })
    for key, _, _, higher, _ in HW_PARAMS:
        out[key].sort(key=lambda c: c['value'], reverse=higher)
    return out


def best_candidate(cands, key, min_score=SCORE_WARN):
    """Best reported value (highest fidelity / shortest time) among values whose
    reliability score is at least `min_score`; falls back to all values."""
    pool = [c for c in cands.get(key, []) if c['score'] >= min_score] or cands.get(key, [])
    return pool[0] if pool else None   # lists are already sorted best-first


def largest_demonstrated_qubits(dm, platform=TWIN_PLATFORM):
    """Largest 'Physical Qubit Count' of an Experimental row for this platform in
    Algorithms & Noise (the only qubit-count column in the databases)."""
    algo = dm.algo_df
    if algo.empty or 'Physical Qubit Count' not in algo.columns:
        return None
    sub = algo[(algo['Platform'] == platform) & (algo['Data Type'] == 'Experimental')]
    best = None
    for _, row in sub.iterrows():
        v = int_value(row.get('Physical Qubit Count'))
        if v and (best is None or v > best[0]):
            best = (int(v), str(row.get('Paper Title', '')), int_value(row.get('Year')))
    return best


# ─── The calculation ──────────────────────────────────────────────────────────────────
DEFAULT_MODEL = {'n_bits': 2048, 'error_budget': 0.10, 'decode_us': ref('decode_time_us'),
                 'error_mode': '2q'}


def estimate(hw, model=None):
    """Resource estimate for Shor on the twin.

    hw: {'f2q': %, 'fro': %, 't2q': µs, 'tro': µs, 'ttr': µs}
    model: {'n_bits', 'error_budget', 'decode_us', 'error_mode' ('2q' or 'worst')}
    Returns a dict with every intermediate value (shown on the site as calculation steps).
    """
    m = dict(DEFAULT_MODEL, **(model or {}))
    n = int(m['n_bits'])
    C, p_th, alpha = ref('C'), ref('p_thres'), ref('alpha')

    e2q = 1 - hw['f2q'] / 100.0
    ero = 1 - hw['fro'] / 100.0
    p = max(e2q, ero) if m['error_mode'] == 'worst' else e2q
    p_th_eff = p_th / (alpha + 1)

    # Time per QEC cycle and its parts (µs)
    parts = {
        '4 × two-qubit gate': 4 * hw['t2q'],
        'Atom transport': hw['ttr'],
        ('Readout' if hw['tro'] >= m['decode_us'] else 'Decoding (classical)'):
            max(hw['tro'], m['decode_us']),
    }
    t_cycle_us = sum(parts.values())

    scale = n / ref('n_bits')
    n_ops = ref('n_lookup_adds') * scale ** 3
    cycles = n_ops * CYCLES_PER_OP
    runtime_s = cycles * t_cycle_us * 1e-6
    patches = PATCHES_REF * scale

    res = {
        'n_bits': n, 'p_phys': p, 'e2q': e2q, 'ero': ero, 'p_th_eff': p_th_eff,
        'cycle_parts_us': parts, 't_cycle_us': t_cycle_us, 'n_ops': n_ops,
        'cycles': cycles, 'runtime_s': runtime_s, 'logical_patches': patches,
        'error_budget': m['error_budget'], 'model': m,
        'below_threshold': p < p_th_eff,
    }
    if not res['below_threshold']:
        res.update(d=None, p_L=None, physical_qubits=None, expected_errors=None)
        return res

    ratio = (alpha + 1) * p / p_th          # = 1/Λ_eff
    d = 3
    while True:
        p_L = 2 * C * ratio ** ((d + 1) / 2)
        expected = p_L * patches * cycles
        if expected <= m['error_budget'] or d >= 401:
            break
        d += 2
    res.update(d=d, p_L=p_L, expected_errors=expected, lambda_eff=1 / ratio,
               qubits_per_patch=2 * d * d - 1,
               physical_qubits=patches * (2 * d * d - 1))
    return res


def validation():
    """The model run with the reference paper's own assumptions, next to the paper."""
    hw = {k: v for k, (v, _) in REF_HW.items()}
    r = estimate(hw, {'n_bits': ref('n_bits'), 'error_budget': DEFAULT_MODEL['error_budget'],
                      'decode_us': ref('decode_time_us'), 'error_mode': '2q'})
    return hw, r


def format_duration(seconds):
    if seconds is None:
        return '—'
    units = [(365.25 * 86400, 'years'), (86400, 'days'), (3600, 'hours'), (60, 'minutes'),
             (1, 'seconds')]
    for size, name in units:
        if seconds >= size:
            v = seconds / size
            return f"{v:,.0f} {name}" if v >= 100 else f"{v:,.1f} {name}"
    return f"{seconds * 1e3:.1f} ms"


def format_count(x):
    if x is None:
        return '—'
    if x >= 1e6:
        return f"{x / 1e6:,.1f} million"
    return f"{x:,.0f}"
