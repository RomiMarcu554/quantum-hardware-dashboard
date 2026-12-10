"""
Digital Twin — Shor resource estimation (classical calculation, no quantum simulation).

The twin takes hardware parameters that were measured and published (the values in the
project's Excel databases) and runs the resource-estimation calculation of a published
Shor paper on top of them. Every paper builds its computer differently (its
"architecture"), so every paper has its own calculation here — one class per paper —
and every class is checked against that paper's own published result (validation).

Papers (all of them are Theoretical-estimate rows of `Algorithms & Noise.xlsx`):
  Superconducting  Gidney & Ekerå 2021  arXiv:1905.09749
  Trapped ions     Lekitsch et al. 2016 (Blueprint)  arXiv:1508.00420
  Trapped ions     Beckman et al. 1996 (Efficient networks)  arXiv:quant-ph/9602016
  Neutral atoms    Zhou et al. 2025  arXiv:2505.15907
  Neutral atoms    Cain et al. 2026  arXiv:2603.28627

Rules: hardware values come only from the databases (or are the paper's own assumption,
or a manual value that the site labels as hypothetical). Every other number is taken from
the paper, and where in the paper is written next to it. Anything the paper does not
state is listed as a MODEL ASSUMPTION.
"""

import math

import pandas as pd

from lib_data import SCORE_WARN, extract_numeric, get_score, is_empty, int_value, norm_title

TWIN_PLATFORMS = ['Superconducting Circuits', 'Trapped Ions', 'Neutral Atoms']

# ─── Hardware parameters the twin can read from the databases ─────────────────────────
#  key: (database columns, unit, higher_is_better, label)
HW_SPEC = {
    'f2q': (['Two-Qubit Gate Fidelity'], '%', True, 'Two-qubit gate fidelity'),
    'fro': (['Readout Fidelity'], '%', True, 'Readout fidelity'),
    't1q': (['Single-Qubit Gate Time'], 'µs', False, 'Single-qubit gate time'),
    't2q': (['Two-Qubit Gate Time'], 'µs', False, 'Two-qubit gate time'),
    'tro': (['Readout Time'], 'µs', False, 'Readout time'),
    'ttr': (['Transport Time'], 'µs', False, 'Transport (move) time'),
    't2':  (['T₂ (Hahn Echo)', 'T₂ (CPMG)', 'T₂* (Ramsey)'], 'µs', True, 'Coherence time T₂'),
}
HW_LABEL = {k: v[3] for k, v in HW_SPEC.items()}
HW_UNIT = {k: v[1] for k, v in HW_SPEC.items()}


def hw_value(cell, unit):
    """Number of a database cell in the parameter's unit, or None.
    Fidelities: a fraction (0.998) is turned into % and anything outside 50–100% is
    dropped (it cannot be read reliably from the cell text)."""
    if is_empty(cell):
        return None
    v = extract_numeric(cell, as_unit=unit)
    if v is None:
        return None
    if unit == '%':
        if v <= 1.0:
            v *= 100.0
        return v if 50.0 <= v < 100.0 else None
    return v if v > 0 else None


def hardware_candidates(dm, platform):
    """Every usable value of every twin parameter in the databases for one platform:
    the platform's hardware database and the Experimental rows of Algorithms & Noise.
    {key: [candidate dicts, best first]}"""
    out = {k: [] for k in HW_SPEC}
    frames = []
    hw = dm.dfs.get(platform, pd.DataFrame())
    if not hw.empty:
        frames.append((hw, f'{platform}.xlsx'))
    algo = dm.algo_df
    if not algo.empty and 'Platform' in algo.columns and 'Data Type' in algo.columns:
        frames.append((algo[(algo['Platform'] == platform) &
                            (algo['Data Type'] == 'Experimental')], 'Algorithms & Noise.xlsx'))
    seen = set()
    for df, db_name in frames:
        for key, (cols, unit, _, _) in HW_SPEC.items():
            for col in cols:
                if col not in df.columns:
                    continue
                for _, row in df.iterrows():
                    cell = row.get(col)
                    v = hw_value(cell, unit)
                    score = get_score(cell) if v is not None else None
                    if v is None or score is None:
                        continue
                    dedup = (key, norm_title(row.get('Paper Title')), round(v, 9))
                    if dedup in seen:
                        continue
                    seen.add(dedup)
                    year = int_value(row.get('Year'))
                    out[key].append({
                        'value': v, 'cell': str(cell), 'paper': str(row.get('Paper Title', '')),
                        'year': int(year) if year else None, 'score': score, 'db': db_name,
                        'column': col,
                    })
    for key, (_, _, higher, _) in HW_SPEC.items():
        out[key].sort(key=lambda c: c['value'], reverse=higher)
    return out


def best_candidate(cands, key, min_score=SCORE_WARN):
    """Best reported value (highest fidelity / coherence, shortest time) among values with
    reliability score ≥ min_score; falls back to all values."""
    pool = [c for c in cands.get(key, []) if c['score'] >= min_score] or cands.get(key, [])
    return pool[0] if pool else None


def largest_demonstrated_qubits(dm, platform):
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
            y = int_value(row.get('Year'))
            best = (int(v), str(row.get('Paper Title', '')), int(y) if y else None)
    return best


# ─── Shared pieces ────────────────────────────────────────────────────────────────────
def p_logical(p, d, C=0.1, p_thres=0.01):
    """Logical error per logical qubit per QEC cycle: C·(p/p_thres)^((d+1)/2).
    Gidney & Ekerå Sec. 2.13 (10^-⌈d/2+1⌉ at p = 0.1%) and Sec. 2.16 (suppression by
    p_thres/p for every +2 of d, threshold ≈ 1%); Zhou et al. Eq. 2 (C = 0.1)."""
    return C * (p / p_thres) ** ((d + 1) / 2)


def physical_error(hw, mode):
    e2q = 1 - hw['f2q'] / 100.0
    if mode == 'worst' and hw.get('fro') is not None:
        return max(e2q, 1 - hw['fro'] / 100.0)
    return e2q


def fmt_time(seconds):
    if seconds is None:
        return '—'
    for size, name in [(365.25 * 86400, 'years'), (86400, 'days'), (3600, 'hours'),
                       (60, 'minutes'), (1, 'seconds')]:
        if seconds >= size:
            v = seconds / size
            return f"{v:,.0f} {name}" if v >= 100 else f"{v:,.1f} {name}"
    return f"{seconds * 1e3:.2f} ms"


def fmt_count(x):
    if x is None:
        return '—'
    if x >= 1e9:
        return f"{x / 1e9:,.2f} billion"
    if x >= 1e6:
        return f"{x / 1e6:,.1f} million"
    return f"{x:,.0f}"


def pct_diff(model, paper):
    return f"{100 * (model - paper) / paper:+.0f}%"


ERROR_MODE_SETTING = ('error_mode', 'Physical error rate p used by the code', '2q',
                      {'2q': '1 − two-qubit gate fidelity',
                       'worst': 'worst of two-qubit gate and readout error'})


class ShorModel:
    """One published Shor resource estimate, re-implemented."""
    key = ''
    platform = ''
    short = ''
    title = ''
    arxiv = ''
    year = None
    n_options = [2048]
    n_default = 2048
    inputs = []               # hardware keys the calculation uses
    ref_hw = {}               # key → (value, where in the paper) — paper's own assumption
    numeric_settings = []     # (key, label, default, min, step, help)
    choice_settings = []      # (key, label, default, {value: label})
    coverage = 'full'         # 'full' or 'partial'
    summary = ''
    reference = []            # (quantity, value, where in the paper)
    assumptions = []          # (item, text)

    def defaults(self):
        s = {k: d for k, _, d, _, _, _ in self.numeric_settings}
        s.update({k: d for k, _, d, _ in self.choice_settings})
        s['n_bits'] = self.n_default
        return s

    def ref_hardware(self):
        return {k: v for k, (v, _) in self.ref_hw.items()}

    def compute(self, hw, s):
        raise NotImplementedError

    def validation(self):
        """(rows, text) — rows: Quantity / Paper / Twin model / Difference."""
        raise NotImplementedError


# ═══ Superconducting — Gidney & Ekerå 2021 ═══════════════════════════════════════════
class GidneyEkera2021(ShorModel):
    key = 'gidney2021'
    platform = 'Superconducting Circuits'
    short = 'Gidney & Ekerå 2021'
    title = 'How to factor 2048 bit RSA integers in 8 hours using 20 million noisy qubits'
    arxiv = '1905.09749'
    year = 2021
    n_options = [1024, 2048, 3072, 4096]
    inputs = ['f2q', 'fro', 't1q', 't2q', 'tro']
    ref_hw = {
        'f2q': (99.9, 'abstract: physical gate error rate 10⁻³'),
        'fro': (99.9, 'abstract: physical gate error rate 10⁻³'),
    }
    numeric_settings = [
        ('react_us', 'Reaction time (µs, classical control)', 10.0, 0.1, 1.0,
         'Measurement → decoder → next operation. Not a hardware value in the database; '
         'default 10 µs from the paper\'s abstract.'),
        ('eps', 'Allowed topological error ε (%)', 10.0, 0.1, 1.0,
         'Probability that the surface code fails during the run, used to choose the code '
         'distance d. MODEL ASSUMPTION — default 10% (90% success).'),
    ]
    choice_settings = [ERROR_MODE_SETTING]
    summary = ('Surface code with lattice surgery on a planar grid; windowed arithmetic with '
               'oblivious carry runways; Ekerå-Håstad variant of Shor.')
    # Table 3 of the paper: n → (d1, d2, c_mul, c_exp, megaqubits, hours per run, risk)
    TABLE3 = {1024: (15, 27, 5, 5, 9.7, 1.3, 0.06), 2048: (15, 27, 5, 5, 20, 5.1, 0.31),
              3072: (17, 29, 4, 5, 38, 12, 0.09), 4096: (17, 31, 4, 5, 55, 22, 0.05)}
    C_SEP = 1024
    reference = [
        ('n_e (exponent length)', '3(n/2 − 1) − 40', 'Table 3 header (Ekerå-Håstad, RSA)'),
        ('c_exp, c_mul (window sizes)', '5, 5 (4 for c_mul at n ≥ 3072)', 'Table 3'),
        ('c_sep (runway separation)', '1024', 'Table 3; Sec. 2.10'),
        ('c_pad (runway padding)', '2 lg n + lg n_e + 10', 'Sec. 2.9'),
        ('Lookup additions', '2·n·n_e/(c_exp·c_mul) · (c_sep+1)/c_sep', 'Eq. 1'),
        ('Lookup time', 't_cycle · d/2 · 2^(c_exp+c_mul)', 'Sec. 2.11'),
        ('Addition time', '2·(c_sep + c_pad) · t_reaction', 'Sec. 2.11'),
        ('Other steps per lookup-addition', '≈ 1 ms (at 1 µs cycle)', 'Sec. 2.11'),
        ('Logical qubit grid', '113·(n/1024) × 63 logical qubits', 'Sec. 2.10'),
        ('Physical qubits per logical qubit', '2(d+1)²', 'Sec. 2.14, Fig. 8'),
        ('Logical error per qubit per cycle', '0.1·(p/1%)^((d+1)/2) = 10^−⌈d/2+1⌉ at p = 0.1%',
         'Sec. 2.13 and 2.16'),
        ('Qubits counted for topological error', '75% of the grid (25% is distillation)',
         'Sec. 2.13'),
        ('Hardware assumptions', 'p = 0.1%, cycle 1 µs, reaction 10 µs', 'abstract'),
    ]
    assumptions = [
        ('Surface-code cycle time', 'MODEL ASSUMPTION — the paper assumes 1 µs and does not '
         'build it from gate times. The twin uses one syndrome-extraction round: 2 single-qubit '
         'gates (Hadamards) + 4 two-qubit gates (CNOTs) + readout — the round described in the '
         'Blueprint paper (Lekitsch et al., Sec. "surface code"), also in the database.'),
        ('"Other steps" time', 'MODEL ASSUMPTION — the paper\'s ≈1 ms at a 1 µs cycle is scaled '
         'with the cycle time (it is code-depth limited data movement).'),
        ('Code distance d', 'MODEL ASSUMPTION — smallest odd d (25 … 51, the paper\'s search '
         'range, Sec. 3.1) whose topological error over the run is ≤ ε. The paper instead '
         'minimises expected spacetime volume including retries.'),
        ('Distillation', 'The level-1 (factory) code distance and distillation error are not '
         'recalculated; the layout (113 × 63 per 1024 bits) is kept from the paper.'),
        ('Problem sizes', 'The formulas are general in n (paper: "our optimizations are not '
         'specific to this choice of n"); the twin offers the sizes of Table 3, which it is '
         'validated against.'),
    ]

    def params(self, n):
        d1, d2, c_mul, c_exp, *_ = self.TABLE3.get(n, (15, 27, 5, 5, None, None, None))
        n_e = 3 * (n / 2 - 1) - 40
        c_pad = 2 * math.log2(n) + math.log2(n_e) + 10
        lookups = 2 * n * n_e / (c_exp * c_mul) * (self.C_SEP + 1) / self.C_SEP
        grid = 113 * (n / self.C_SEP) * 63
        return dict(n_e=n_e, c_pad=c_pad, c_mul=c_mul, c_exp=c_exp, lookups=lookups,
                    grid=grid, d_paper=d2)

    def cycle_us(self, hw):
        return 2 * hw['t1q'] + 4 * hw['t2q'] + hw['tro']

    def _run(self, n, d, t_cyc_us, react_us, p):
        q = self.params(n)
        t_lookup = t_cyc_us * 1e-6 * d / 2 * 2 ** (q['c_exp'] + q['c_mul'])
        t_add = 2 * (self.C_SEP + q['c_pad']) * react_us * 1e-6
        t_other = 1e-3 * t_cyc_us / 1.0
        per_op = t_lookup + t_add + t_other
        runtime = q['lookups'] * per_op
        cycles = runtime / (t_cyc_us * 1e-6)
        p_topo = p_logical(p, d) * 0.75 * q['grid'] * cycles
        phys = q['grid'] * 2 * (d + 1) ** 2
        return dict(q, t_lookup=t_lookup, t_add=t_add, t_other=t_other, per_op=per_op,
                    runtime=runtime, cycles=cycles, p_topo=p_topo, phys=phys)

    def compute(self, hw, s, t_cycle_override=None, d_fixed=None):
        n = int(s['n_bits'])
        p = physical_error(hw, s['error_mode'])
        t_cyc = t_cycle_override or self.cycle_us(hw)
        eps = s['eps'] / 100.0
        res = dict(model=self, n_bits=n, p_phys=p, p_th=0.01, t_cycle_us=t_cyc,
                   cycle_parts_us={'2 × single-qubit gate': 2 * hw['t1q'],
                                   '4 × two-qubit gate': 4 * hw['t2q'],
                                   'Readout': hw['tro']} if not t_cycle_override else None,
                   below_threshold=p < 0.01, notes=[])
        if not res['below_threshold']:
            res.update(status='infeasible', d=None, physical_qubits=None,
                       logical_qubits=self.params(n)['grid'], runtime_s=None)
            res['notes'].append(f"p = {100 * p:.3f}% is not below the surface-code threshold "
                                "≈ 1% (paper Sec. 2.16): error correction cannot work.")
            res['steps'] = self._steps(res, None)
            return res
        if d_fixed:
            d = d_fixed
            r = self._run(n, d, t_cyc, s['react_us'], p)
        else:
            d = 25
            while True:
                r = self._run(n, d, t_cyc, s['react_us'], p)
                if r['p_topo'] <= eps or d >= 51:
                    break
                d += 2
        res.update(d=d, run=r, logical_qubits=r['grid'], physical_qubits=r['phys'],
                   runtime_s=r['runtime'], status='ok')
        if r['p_topo'] > eps:
            res['status'] = 'warn'
            res['notes'].append(f"Even d = 51 (the paper's largest) leaves a topological error of "
                                f"{100 * r['p_topo']:.0f}% > ε.")
        parts = {'Lookup (code-depth limited)': r['t_lookup'],
                 'Addition (reaction limited)': r['t_add'], 'Other steps': r['t_other']}
        lim = max(parts, key=parts.get)
        res['limiting'] = (f"{lim}: {100 * parts[lim] / r['per_op']:.0f}% of each "
                           f"{r['per_op'] * 1e3:.1f} ms lookup-addition")
        res['op_parts_s'] = parts
        res['steps'] = self._steps(res, r)
        return res

    def _steps(self, res, r):
        n = res['n_bits']
        q = self.params(n)
        lines = [
            f"Physical error rate p = {100 * res['p_phys']:.4f}% "
            f"({'below' if res['below_threshold'] else 'NOT below'} the ≈1% threshold)",
            f"Surface-code cycle = {res['t_cycle_us']:.3g} µs",
            f"n_e = 3(n/2 − 1) − 40 = {q['n_e']:,.0f}; c_pad = 2·lg n + lg n_e + 10 = {q['c_pad']:.1f}",
            f"Lookup additions (Eq. 1) = 2·{n}·{q['n_e']:,.0f}/({q['c_exp']}·{q['c_mul']}) · "
            f"1025/1024 = {q['lookups']:,.0f}",
            f"Logical qubits = 113·({n}/1024) × 63 = {q['grid']:,.0f}",
        ]
        if r:
            lines += [
                f"Code distance d = {res['d']} (topological error {100 * r['p_topo']:.1f}%)",
                f"Lookup = {res['t_cycle_us']:.3g} µs · {res['d']}/2 · 2^{q['c_exp'] + q['c_mul']} = "
                f"{r['t_lookup'] * 1e3:.2f} ms; addition = 2·(1024 + {q['c_pad']:.1f})·"
                f"{res['run']['t_add'] / (2 * (1024 + q['c_pad'])) * 1e6:.3g} µs = "
                f"{r['t_add'] * 1e3:.2f} ms; other = {r['t_other'] * 1e3:.2f} ms",
                f"Runtime = {q['lookups']:,.0f} × {r['per_op'] * 1e3:.2f} ms = "
                f"**{fmt_time(r['runtime'])}**",
                f"Physical qubits = {q['grid']:,.0f} × 2·({res['d']}+1)² = "
                f"**{fmt_count(r['phys'])}**",
            ]
        return lines

    def validation(self):
        rows = []
        s = dict(self.defaults(), error_mode='2q')
        hw = {'f2q': 99.9, 'fro': 99.9, 't1q': 0, 't2q': 0, 'tro': 0}
        for n, (d1, d2, c_mul, c_exp, mq, hours, risk) in self.TABLE3.items():
            r = self.compute(hw, dict(s, n_bits=n), t_cycle_override=1.0, d_fixed=d2)
            rows.append({'Quantity': f'Runtime per run, n = {n} (d = {d2})',
                         'Paper': f'{hours} hours (Table 3)',
                         'Twin model': f"{r['runtime_s'] / 3600:.2f} hours",
                         'Difference': pct_diff(r['runtime_s'] / 3600, hours)})
            rows.append({'Quantity': f'Physical qubits, n = {n}',
                         'Paper': f'{mq} million (Table 3)',
                         'Twin model': fmt_count(r['physical_qubits']),
                         'Difference': pct_diff(r['physical_qubits'] / 1e6, mq)})
        r = self.compute(hw, dict(s, n_bits=2048), t_cycle_override=1.0, d_fixed=27)
        rows.append({'Quantity': 'Time per lookup-addition, n = 2048',
                     'Paper': '≈ 37 ms (Sec. 2.11, rounded up)',
                     'Twin model': f"{r['run']['per_op'] * 1e3:.1f} ms",
                     'Difference': pct_diff(r['run']['per_op'] * 1e3, 37)})
        rows.append({'Quantity': 'Physical qubits, n = 2048 (hand calculation)',
                     'Paper': '≈ 23 million (Sec. 2.14)',
                     'Twin model': fmt_count(r['physical_qubits']),
                     'Difference': pct_diff(r['physical_qubits'] / 1e6, 23)})
        text = ("The paper's hardware assumptions are used (p = 0.1%, 1 µs cycle, 10 µs reaction) "
                "with the code distance of each row of Table 3. Runtimes match Table 3 within a "
                "few percent. Qubit counts are 10–15% higher than Table 3 because the twin uses "
                "the paper's simple layout of Sec. 2.10–2.14 (226 × 63 logical qubits for n = 2048, "
                "23 million qubits in the paper's own hand calculation); Table 3 comes from the "
                "authors' script, which also shrinks the distillation factories (paper Sec. 2.14). "
                "So the twin is slightly conservative in qubits. The title's \"8 hours\" is the "
                "expected time including retries (31% retry risk in Table 3); the twin gives the "
                "time of one run.")
        return rows, text


# ═══ Trapped ions — Lekitsch et al. (Blueprint) ═══════════════════════════════════════
class Blueprint2016(ShorModel):
    key = 'blueprint2016'
    platform = 'Trapped Ions'
    short = 'Lekitsch et al. (Blueprint)'
    title = 'Blueprint for a microwave trapped-ion quantum computer'
    arxiv = '1508.00420'
    year = 2016
    n_options = [1024, 2048]
    inputs = ['f2q', 't1q', 'tro', 't2q']
    ref_hw = {
        'f2q': (99.9, '"gate and memory error probability of 0.1%"'),
        't1q': (2.5, '"single qubit gate time of 2.5 µs"'),
        'tro': (25.0, '"measurement time of 25 µs"'),
    }
    numeric_settings = [
        ('block_us', 'Shuttling + two-qubit gates per cycle (µs)', 95.0, 1.0, 5.0,
         'Part of the 125 µs cycle that is not single-qubit gates or readout: '
         '125 − 25 − 2×2.5 = 95 µs (derived from the paper). Used when the option below '
         'is the paper value.'),
    ]
    choice_settings = [
        ('block_mode', 'Shuttling + two-qubit gate part of the cycle', 'paper',
         {'paper': 'Paper value (95 µs, shuttling and microwave gates together)',
          'db': '4 × two-qubit gate time from the database (no shuttling — no ion transport '
                'time in the database)'}),
    ]
    coverage = 'partial'
    summary = ('Microwave-driven ions in modules with ion shuttling; surface code with defect '
               'braiding (after Fowler et al. 2012). The paper gives results, not formulas: the '
               'twin scales them with the cycle time and the problem size.')
    reference = [
        ('Runtime, 2048 bit', '≈ 110 days', 'Sec. "Error correction" (end)'),
        ('Runtime, 1024 bit', '≈ 14 days', 'same paragraph'),
        ('Physical qubits', '10⁹ ions (about the same for 1024 and 2048 bit)', 'same paragraph'),
        ('Single-qubit gate time', '2.5 µs', 'same paragraph'),
        ('Measurement time', '25 µs', 'same paragraph'),
        ('Error correction cycle', '≈ 125 µs, including shuttling and two-qubit gates',
         'same paragraph'),
        ('Physical error rate', '0.1% (gates and memory)', 'same paragraph'),
        ('Syndrome round', '4 CNOTs (+ 2 Hadamards for X-type checks)', 'Sec. "surface code"'),
    ]
    assumptions = [
        ('Runtime vs. cycle time', 'MODEL ASSUMPTION — runtime is proportional to the error-'
         'correction cycle time (the logical operations are a fixed number of cycles).'),
        ('Runtime vs. problem size', 'Runtime ∝ n³. Supported by the paper\'s own two results: '
         '110 days × (1024/2048)³ = 13.8 days vs. 14 days stated.'),
        ('Cycle time', 't_cycle = 2·t_1Q + t_readout + (shuttling + two-qubit gates). With the '
         'paper\'s values: 5 + 25 + 95 = 125 µs.'),
        ('Fidelity', 'NOT MODELLED — the paper gives results only for 0.1% error. A worse '
         'fidelity makes the result invalid (the code would need more qubits and time); a '
         'better one is not credited (the paper mentions ≈10 days at 0.01% together with other '
         'architecture changes, which cannot be separated).'),
        ('Physical qubits', 'Kept at 10⁹ ions — the paper gives no formula for it.'),
    ]

    def compute(self, hw, s, t_cycle_override=None):
        n = int(s['n_bits'])
        p = 1 - hw['f2q'] / 100.0
        block = s['block_us'] if s['block_mode'] == 'paper' else 4 * hw['t2q']
        parts = {'2 × single-qubit gate': 2 * hw['t1q'], 'Readout': hw['tro'],
                 ('Shuttling + two-qubit gates (paper)' if s['block_mode'] == 'paper'
                  else '4 × two-qubit gate'): block}
        t_cyc = t_cycle_override or sum(parts.values())
        runtime = 110 * 86400 * (t_cyc / 125.0) * (n / 2048) ** 3
        res = dict(model=self, n_bits=n, p_phys=p, t_cycle_us=t_cyc, cycle_parts_us=parts,
                   below_threshold=True, d=None, logical_qubits=None, physical_qubits=1e9,
                   runtime_s=runtime, status='ok', notes=[])
        if p > 0.001 + 1e-12:
            res['status'] = 'warn'
            res['notes'].append(f"p = {100 * p:.3f}% is worse than the paper's 0.1% assumption — "
                                "this result is outside the paper's validity (more qubits and "
                                "time would be needed; not modelled).")
        else:
            res['notes'].append(f"p = {100 * p:.3f}% meets the paper's 0.1% assumption. Lower "
                                "error is not credited by this model.")
        if s['block_mode'] == 'db':
            res['notes'].append("Ion shuttling time is not included (no ion transport time in the "
                                "database), so this cycle time is a lower bound.")
        lim = max(parts, key=parts.get)
        res['limiting'] = f"{lim}: {100 * parts[lim] / t_cyc:.0f}% of each {t_cyc:,.0f} µs cycle"
        res['steps'] = [
            f"Cycle = " + " + ".join(f"{v:,.3g} µs" for v in parts.values()) + f" = {t_cyc:,.1f} µs",
            f"Runtime = 110 days × ({t_cyc:,.1f} µs / 125 µs) × ({n}/2048)³ = **{fmt_time(runtime)}**",
            "Physical qubits = 10⁹ ions (paper)",
        ]
        return res

    def validation(self):
        hw = {'f2q': 99.9, 't1q': 2.5, 'tro': 25.0, 't2q': 0}
        s = self.defaults()
        r2 = self.compute(hw, dict(s, n_bits=2048))
        r1 = self.compute(hw, dict(s, n_bits=1024))
        rows = [
            {'Quantity': 'Cycle time', 'Paper': '≈ 125 µs', 'Twin model': f"{r2['t_cycle_us']:.0f} µs",
             'Difference': pct_diff(r2['t_cycle_us'], 125)},
            {'Quantity': 'Runtime, 2048 bit', 'Paper': '≈ 110 days', 'Twin model': fmt_time(r2['runtime_s']),
             'Difference': pct_diff(r2['runtime_s'], 110 * 86400)},
            {'Quantity': 'Runtime, 1024 bit', 'Paper': '≈ 14 days', 'Twin model': fmt_time(r1['runtime_s']),
             'Difference': pct_diff(r1['runtime_s'], 14 * 86400)},
            {'Quantity': 'Physical qubits', 'Paper': '10⁹', 'Twin model': fmt_count(r2['physical_qubits']),
             'Difference': '0% (taken from the paper)'},
        ]
        text = ("The 2048-bit runtime and the qubit count are taken from the paper, so they match by "
                "construction. The real check is the 1024-bit runtime: the n³ scaling gives 13.8 "
                "days against the paper's 14 days. This model is PARTIAL: the paper does not give "
                "its formulas, so only the cycle time and the problem size can be changed.")
        return rows, text


# ═══ Trapped ions — Beckman et al. 1996 (no error correction) ═════════════════════════
class Beckman1996(ShorModel):
    key = 'beckman1996'
    platform = 'Trapped Ions'
    short = 'Beckman et al. 1996'
    title = 'Efficient networks for quantum factoring'
    arxiv = 'quant-ph/9602016'
    year = 1996
    n_options = [15, 128, 432, 1024, 2048]
    n_default = 432
    inputs = ['f2q', 't1q', 't2']
    ref_hw = {'t1q': (100.0, '"unlikely that more than 10⁴ operations could be implemented per '
                             'second" → 100 µs per pulse (derived)')}
    summary = ('Linear ion trap (Cirac-Zoller) running Shor directly, WITHOUT error correction. '
               'Counts qubits and laser pulses; the hardware decides time and success.')
    reference = [
        ('Qubits (ions)', '5K + 1 for a K-bit number', 'abstract'),
        ('Elementary gates', '≈ 72 K³', 'abstract'),
        ('Laser pulses', '≈ 396 K³', 'abstract'),
        ('432-bit example', '≈ 2160 ions and 3×10¹⁰ laser pulses', 'Introduction'),
        ('Speed', '"unlikely that more than 10⁴ operations could be implemented per second"',
         'Introduction'),
    ]
    assumptions = [
        ('No error correction', 'As in the paper: every physical qubit is a logical qubit.'),
        ('Time per laser pulse', 'MODEL ASSUMPTION — one laser pulse ≈ one single-qubit gate '
         'time from the database.'),
        ('Success probability', 'MODEL ASSUMPTION — every one of the 72K³ gates must succeed: '
         'P ≈ exp(−72K³ · p), p = 1 − two-qubit gate fidelity.'),
        ('Coherence', 'The paper warns that the run time "is likely to outstrip by far the '
         'decoherence time"; the twin compares the runtime with T₂ from the database.'),
    ]

    def compute(self, hw, s, t_cycle_override=None):
        K = int(s['n_bits'])
        p = 1 - hw['f2q'] / 100.0
        qubits = 5 * K + 1
        gates = 72 * K ** 3
        pulses = 396 * K ** 3
        t_pulse = t_cycle_override or hw['t1q']
        runtime = pulses * t_pulse * 1e-6
        log10_success = -gates * p / math.log(10)
        res = dict(model=self, n_bits=K, p_phys=p, t_cycle_us=t_pulse, cycle_parts_us=None,
                   below_threshold=True, d=None, logical_qubits=qubits, physical_qubits=qubits,
                   runtime_s=runtime, status='infeasible', notes=[])
        res['notes'].append(f"Without error correction the run succeeds with probability ≈ "
                            f"10^{log10_success:,.0f} (every one of {gates:.2e} gates must work).")
        if hw.get('t2'):
            ratio = runtime / (hw['t2'] * 1e-6)
            res['notes'].append(f"Runtime is {ratio:,.3g}× the coherence time T₂ = "
                                f"{fmt_time(hw['t2'] * 1e-6)}.")
        res['limiting'] = 'No error correction: errors and decoherence, not time'
        res['steps'] = [
            f"Qubits = 5K + 1 = 5·{K} + 1 = **{qubits:,}**",
            f"Laser pulses = 396·K³ = {pulses:.3e}; gates = 72·K³ = {gates:.3e}",
            f"Runtime = pulses × {t_pulse:g} µs = **{fmt_time(runtime)}**",
            f"Success ≈ exp(−72K³·p) = 10^{log10_success:,.1f}",
        ]
        return res

    def validation(self):
        r = self.compute({'f2q': 99.9, 't1q': 100.0, 't2': None}, dict(self.defaults(), n_bits=432))
        rows = [
            {'Quantity': 'Ions, 432 bit', 'Paper': '≈ 2160', 'Twin model': f"{r['physical_qubits']:,}",
             'Difference': pct_diff(r['physical_qubits'], 2160)},
            {'Quantity': 'Laser pulses, 432 bit', 'Paper': '≈ 3×10¹⁰',
             'Twin model': f"{396 * 432 ** 3:.2e}", 'Difference': pct_diff(396 * 432 ** 3, 3e10)},
            {'Quantity': 'Runtime at 10⁴ operations/s', 'Paper': 'not stated',
             'Twin model': fmt_time(r['runtime_s']), 'Difference': '—'},
        ]
        text = ("The paper's formulas (5K+1 ions, 396K³ pulses) reproduce its 432-bit example. The "
                "paper does not give a runtime; at its own upper speed (10⁴ operations per second) "
                "the twin gives the value in the table. The paper's point — and the twin's — is that "
                "without error correction this cannot succeed.")
        return rows, text


# ═══ Neutral atoms — Zhou et al. 2025 ═════════════════════════════════════════════════
class Zhou2025(ShorModel):
    key = 'zhou2025'
    platform = 'Neutral Atoms'
    short = 'Zhou et al. 2025'
    title = ('Resource Analysis of Low-Overhead Transversal Architectures for Reconfigurable '
             'Atom Arrays')
    arxiv = '2505.15907'
    year = 2025
    n_options = [512, 1024, 1536, 2048, 3072, 4096]
    inputs = ['f2q', 'fro', 't2q', 'tro', 'ttr']
    ref_hw = {
        'f2q': (99.9, 'uniform physical error 0.1% (Sec. III.4)'),
        'fro': (99.9, 'uniform physical error 0.1% (Sec. III.4)'),
        't2q': (1.0, 'Table I: gate time 1 µs'),
        'tro': (500.0, 'Table I: measure time 500 µs'),
        'ttr': (500.0, 'Sec. IV.2: patch move ≈ 500 µs'),
    }
    numeric_settings = [
        ('decode_us', 'Decoding time per round (µs, classical)', 500.0, 0.1, 50.0,
         'Not a hardware value in the database. Default 500 µs from the paper, Table I.'),
        ('eps', 'Allowed total error ε (%)', 10.0, 0.1, 1.0,
         'Expected logical errors over the run, used to choose d. MODEL ASSUMPTION — the paper '
         'does not state its budget; default 10% = the 90% success used by Cain et al. 2026.'),
    ]
    choice_settings = [ERROR_MODE_SETTING]
    summary = ('Rotated surface code with fast transversal gates (one syndrome round per gate) '
               'and atom moves; windowed arithmetic, Ekerå-Håstad variant.')
    N_OPS, T_LOOK, T_ADD, CYC_MS, D_REF, Q_REF = 1.07e6, 0.17, 0.28, 1.0, 27, 19e6
    ALPHA, C, P_TH = 1 / 6, 0.1, 0.01
    reference = [
        ('Result', '19 million qubits, 5.6 days, 1 ms QEC cycle', 'abstract'),
        ('Code distance', '27', 'Table II'),
        ('Lookup-additions', '≈ 1.07×10⁶; lookup 0.17 s, addition 0.28 s', 'Sec. IV.2'),
        ('Cycles per lookup-addition', '(0.17 + 0.28) s / 1 ms = 450', 'derived from Sec. IV.2'),
        ('Logical error per CNOT', '2C·((αx+1)·p/p_thres)^((d+1)/2), x = 1', 'Eq. 4'),
        ('C, p_thres, α', '0.1, 1%, 1/6', 'Sec. III.4'),
        ('Effective threshold', 'p_thres/(α+1) = 0.86%', 'Eq. 5, Fig. 6'),
        ('Atoms per code block', 'd² data + d²−1 ancilla', 'Sec. II.3'),
        ('Timescales', 'gate 1 µs, measure 500 µs, decode 500 µs, move ≈ 500 µs',
         'Table I, Sec. IV.2'),
        ('Syndrome round', '4 CNOTs', 'Sec. III.4'),
    ]
    assumptions = [
        ('QEC cycle time', 'MODEL ASSUMPTION — t_cycle = 4·t_2Q + t_transport + max(t_readout, '
         't_decode). With Table I values: 1.004 ms ≈ the paper\'s 1 ms.'),
        ('Runtime', 'lookup-additions × 450 cycles × t_cycle. Cycles per operation do not depend '
         'on d (transversal gates: O(1) rounds per gate, Sec. II.4).'),
        ('Code distance d', 'MODEL ASSUMPTION — smallest odd d with p_L × patches × cycles ≤ ε.'),
        ('Logical patches', '19×10⁶ / (2·27²−1) ≈ 13,040, derived from the paper\'s result.'),
        ('Problem size n ≠ 2048', 'EXTRAPOLATION — operations scaled as (n/2048)³ (Shor is '
         'O(n³), Sec. III.2), patches as n/2048. Less reliable away from 2048.'),
        ('Not modelled', 'Idle errors (paper assumes 10 s coherence), atom loss, the qubits vs. '
         'runtime trade-off (Fig. 14d is a figure only), qLDPC memory.'),
    ]

    @property
    def patches_ref(self):
        return self.Q_REF / (2 * self.D_REF ** 2 - 1)

    def compute(self, hw, s, t_cycle_override=None, d_fixed=None):
        n = int(s['n_bits'])
        p = physical_error(hw, s['error_mode'])
        p_th_eff = self.P_TH / (self.ALPHA + 1)
        dec = s['decode_us']
        parts = {'4 × two-qubit gate': 4 * hw['t2q'], 'Atom transport': hw['ttr'],
                 ('Readout' if hw['tro'] >= dec else 'Decoding (classical)'): max(hw['tro'], dec)}
        t_cyc = t_cycle_override or sum(parts.values())
        scale = n / 2048
        n_ops = self.N_OPS * scale ** 3
        cpo = (self.T_LOOK + self.T_ADD) / (self.CYC_MS * 1e-3)
        cycles = n_ops * cpo
        runtime = cycles * t_cyc * 1e-6
        patches = self.patches_ref * scale
        res = dict(model=self, n_bits=n, p_phys=p, p_th=p_th_eff, t_cycle_us=t_cyc,
                   cycle_parts_us=parts, below_threshold=p < p_th_eff, logical_qubits=patches,
                   runtime_s=runtime, notes=[])
        lim = max(parts, key=parts.get)
        res['limiting'] = f"{lim}: {100 * parts[lim] / t_cyc:.0f}% of each {t_cyc:,.0f} µs cycle"
        steps = [
            f"Physical error rate p = {100 * p:.4f}%; effective threshold p_thres/(α+1) = "
            f"{100 * p_th_eff:.3f}% → {'below' if res['below_threshold'] else 'NOT below'}",
            "Cycle = " + " + ".join(f"{v:,.3g} µs" for v in parts.values()) + f" = {t_cyc:,.1f} µs",
            f"Lookup-additions = 1.07×10⁶ × ({n}/2048)³ = {n_ops:,.3g}; × {cpo:.0f} cycles = "
            f"{cycles:,.3g} cycles",
            f"Runtime = {cycles:,.3g} × {t_cyc:,.1f} µs = **{fmt_time(runtime)}**",
            f"Logical patches = 13,040 × ({n}/2048) = {patches:,.0f}",
        ]
        if not res['below_threshold']:
            res.update(status='infeasible', d=None, physical_qubits=None, steps=steps)
            res['notes'].append(f"p = {100 * p:.3f}% is not below the {100 * p_th_eff:.2f}% "
                                "threshold: adding qubits cannot fix errors.")
            return res
        ratio = (self.ALPHA + 1) * p / self.P_TH
        d = d_fixed or 3
        while True:
            p_L = 2 * self.C * ratio ** ((d + 1) / 2)
            expected = p_L * patches * cycles
            if d_fixed or expected <= s['eps'] / 100.0 or d >= 401:
                break
            d += 2
        phys = patches * (2 * d * d - 1)
        res.update(status='ok', d=d, physical_qubits=phys, expected_errors=expected, p_L=p_L)
        steps += [f"Code distance d = {d} (p_L = {p_L:.2e} per patch per cycle; expected logical "
                  f"errors in the run = {expected:.3f})",
                  f"Physical qubits = {patches:,.0f} × (2·{d}²−1) = **{fmt_count(phys)}**"]
        res['steps'] = steps
        return res

    def validation(self):
        hw = self.ref_hardware()
        s = dict(self.defaults(), error_mode='2q')
        r = self.compute(hw, s, d_fixed=27)
        ra = self.compute(hw, s)
        rows = [
            {'Quantity': 'QEC cycle time', 'Paper': '1 ms', 'Twin model': f"{r['t_cycle_us'] / 1000:.3f} ms",
             'Difference': pct_diff(r['t_cycle_us'], 1000)},
            {'Quantity': 'Runtime', 'Paper': '5.6 days', 'Twin model': fmt_time(r['runtime_s']),
             'Difference': pct_diff(r['runtime_s'], 5.6 * 86400)},
            {'Quantity': 'Physical qubits (d = 27)', 'Paper': '19 million',
             'Twin model': fmt_count(r['physical_qubits']), 'Difference': pct_diff(r['physical_qubits'], 19e6)},
            {'Quantity': 'Code distance chosen by the twin (ε = 10%)', 'Paper': '27',
             'Twin model': str(ra['d']), 'Difference': f"{ra['d'] - 27:+d}"},
            {'Quantity': 'Physical qubits with that d', 'Paper': '19 million',
             'Twin model': fmt_count(ra['physical_qubits']), 'Difference': pct_diff(ra['physical_qubits'], 19e6)},
        ]
        text = (f"With the paper's d = 27 the runtime and qubits are reproduced. Choosing d by itself "
                f"with a 10% error budget, the twin picks d = {ra['d']} — one step more: at d = 27 it "
                f"expects {r['expected_errors']:.2f} logical errors over the run, just above 10%. The "
                f"paper does not state its budget and adds up errors per gadget (Eq. 4), so the twin "
                f"is slightly conservative. Partly circular: operations and patches come from this "
                f"paper; the check confirms the error/code-distance and cycle-time parts.")
        return rows, text


# ═══ Neutral atoms — Cain et al. 2026 (high-rate qLDPC codes) ═════════════════════════
class Cain2026(ShorModel):
    key = 'cain2026'
    platform = 'Neutral Atoms'
    short = 'Cain et al. 2026'
    title = "Shor's algorithm is possible with as few as 10,000 reconfigurable atomic qubits"
    arxiv = '2603.28627'
    year = 2026
    n_options = [2048]
    inputs = ['f2q', 't2q', 'tro', 'ttr']
    ref_hw = {'f2q': (99.9, 'p = 0.1% used for the code performance (Fig. 2a, App. A)')}
    numeric_settings = [
        ('decode_us', 'Decoding time per round (µs, classical)', 500.0, 0.1, 50.0,
         'Used only to build the cycle time from the database (same cycle formula as the '
         'Zhou et al. model). Default 500 µs.'),
    ]
    choice_settings = [
        ('arch', 'Architecture (paper)', 'balanced',
         {'balanced': 'Balanced — LP processor code (τ_Toff ≈ 10·2d/3)',
          'space': 'Space-efficient — BB processor code (τ_Toff ≈ 43·2d/3)'}),
        ('memory', 'Memory code (paper)', 'lp24',
         {'lp24': 'lp³·⁷₂₄ memory (≤ 1480 logical qubits)',
          'lp20': 'lp³·⁷₂₀ memory (≤ 1224 logical qubits)'}),
        ('cycle_mode', 'Cycle time', 'db',
         {'db': 'Built from the database (4·t_2Q + transport + max(readout, decoding))',
          'paper': 'Paper value: 1 ms per cycle'}),
    ]
    coverage = 'partial'
    summary = ('High-rate qLDPC codes (lifted-product / bivariate-bicycle) on reconfigurable '
               'atoms; Pauli-based computation where each Toffoli takes τ_Toff cycles. RSA-2048 '
               'circuit of Gidney & Ekerå (6.5×10⁹ Toffoli gates).')
    TOFF = 6.5e9
    D = 20
    TAU = {'balanced': 10, 'space': 43}
    QUBITS = {('space', 'lp20'): 9739, ('balanced', 'lp20'): 11961,
              ('space', 'lp24'): 11033, ('balanced', 'lp24'): 13255}
    reference = [
        ('Toffoli gates, RSA-2048', '6.5×10⁹ (circuit of Ref. [18])', 'Fig. 3a label'),
        ('Time per Toffoli', 'τ ≈ 10·2d/3 (balanced), 43·2d/3 (space-efficient) cycles', 'p. 5'),
        ('Processor code distance', 'd ≤ 20 ([[1122,148,≤20]] LP code)', 'p. 4'),
        ('Qubits', '9,739 / 11,961 (lp20 memory), 11,033 / 13,255 (lp24 memory)', 'p. 5'),
        ('Runtime RSA-2048 at 1 ms/cycle', '≈ 1.0×10⁴ days (balanced), 4.3×10⁴ days '
         '(space-efficient)', 'Fig. 3b labels'),
        ('Error-rate requirement', 'ECC-256 needs p = 0.093% (lp24); RSA-2048 needs "slightly '
         'reduced physical error rates"', 'p. 5'),
    ]
    assumptions = [
        ('Runtime', 'Toffoli count × τ_Toff × t_cycle, with d = 20 (this reproduces both Fig. 3b '
         'runtimes).'),
        ('Cycle time', 'MODEL ASSUMPTION when built from the database — the paper only assumes '
         '1 ms per cycle; the twin uses the same cycle formula as the Zhou et al. model.'),
        ('Fidelity', 'PARTIAL — the logical error vs. p is only given as a plot (Fig. 2a), which '
         'the twin may not read. The twin only checks p against the paper\'s stated 0.093%.'),
        ('Qubits', 'Taken from the paper for each architecture; not recalculated.'),
        ('Problem size', 'Only RSA-2048 (the paper\'s Toffoli count is for that size).'),
    ]

    def compute(self, hw, s, t_cycle_override=None):
        p = 1 - hw['f2q'] / 100.0
        dec = s['decode_us']
        parts = {'4 × two-qubit gate': 4 * hw['t2q'], 'Atom transport': hw['ttr'],
                 ('Readout' if hw['tro'] >= dec else 'Decoding (classical)'): max(hw['tro'], dec)}
        if t_cycle_override:
            t_cyc, parts = t_cycle_override, None
        elif s['cycle_mode'] == 'paper':
            t_cyc, parts = 1000.0, None
        else:
            t_cyc = sum(parts.values())
        tau = self.TAU[s['arch']] * 2 * self.D / 3
        runtime = self.TOFF * tau * t_cyc * 1e-6
        qubits = self.QUBITS[(s['arch'], s['memory'])]
        res = dict(model=self, n_bits=2048, p_phys=p, t_cycle_us=t_cyc, cycle_parts_us=parts,
                   below_threshold=True, d=self.D, logical_qubits=1480 if s['memory'] == 'lp24' else 1224,
                   physical_qubits=qubits, runtime_s=runtime, status='ok', notes=[])
        if p >= 0.00093:
            res['status'] = 'warn'
            res['notes'].append(f"p = {100 * p:.3f}% is not below 0.093%; the paper says RSA-2048 "
                                "needs an error rate slightly below that. Result not valid.")
        else:
            res['notes'].append(f"p = {100 * p:.3f}% is below 0.093%. The paper says RSA-2048 needs "
                                "a rate \"slightly\" below 0.093% without an exact value — check "
                                "against Fig. 2a of the paper.")
        if parts:
            lim = max(parts, key=parts.get)
            res['limiting'] = f"{lim}: {100 * parts[lim] / t_cyc:.0f}% of each {t_cyc:,.0f} µs cycle"
        else:
            res['limiting'] = 'Sequential Toffoli gates (one at a time)'
        res['steps'] = [
            f"Cycle = {t_cyc:,.1f} µs" + ("" if not parts else " (= " + " + ".join(
                f"{v:,.3g} µs" for v in parts.values()) + ")"),
            f"τ_Toff = {self.TAU[s['arch']]} · 2·{self.D}/3 = {tau:.1f} cycles",
            f"Runtime = 6.5×10⁹ × {tau:.1f} × {t_cyc:,.1f} µs = **{fmt_time(runtime)}**",
            f"Physical qubits = **{qubits:,}** (paper)",
        ]
        return res

    def validation(self):
        hw = {'f2q': 99.9, 't2q': 0, 'tro': 0, 'ttr': 0}
        rows = []
        for arch, days in (('balanced', 1.0e4), ('space', 4.3e4)):
            r = self.compute(hw, dict(self.defaults(), arch=arch, cycle_mode='paper'))
            rows.append({'Quantity': f"Runtime RSA-2048, {arch.replace('space', 'space-efficient')}",
                         'Paper': f"{days:.1e} days (Fig. 3b)",
                         'Twin model': f"{r['runtime_s'] / 86400:,.0f} days",
                         'Difference': pct_diff(r['runtime_s'] / 86400, days)})
        rows.append({'Quantity': 'Physical qubits (balanced, lp24)', 'Paper': '13,255',
                     'Twin model': '13,255', 'Difference': '0% (taken from the paper)'})
        text = ("Both runtimes of Fig. 3b are reproduced from the stated Toffoli count, τ_Toff and "
                "d = 20 at 1 ms per cycle. This model is PARTIAL: the dependence on fidelity is only "
                "in a plot of the paper, so the twin can change the cycle time but not credit a "
                "better fidelity.")
        return rows, text


MODELS = [GidneyEkera2021(), Blueprint2016(), Beckman1996(), Zhou2025(), Cain2026()]
MODELS_BY_PLATFORM = {p: [m for m in MODELS if m.platform == p] for p in TWIN_PLATFORMS}
