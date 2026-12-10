# A Digital Twin for Shor's Algorithm: Methodology of the Resource Calculations

*Quantum Hardware Characterization Project — technical note accompanying the "Digital Twin (Shor)" page of the dashboard.*

## Abstract

This note describes how the Digital Twin of the dashboard estimates the resources needed to run Shor's factoring algorithm on a given quantum-computing platform. The twin is a **classical resource calculation**, not a quantum simulation. It combines two kinds of published information: (i) **hardware parameters** that were measured in experiments and recorded in the project's databases (gate fidelities, gate times, readout times, transport times, coherence times), and (ii) the **architecture and algorithm model** of a published Shor resource-estimation paper (how many logical operations are needed, how an error-correction cycle is built, how logical errors are suppressed). For every reference paper we re-implement its calculation, validate it against the numbers that paper publishes, and then replace the paper's assumed hardware with measured hardware. Five reference papers are implemented, covering superconducting circuits, trapped ions and neutral atoms. Every number used is either taken from the databases, taken from the reference paper (with its location), or explicitly labelled as a model assumption.

## 1. Introduction

Shor's algorithm factors an $n$-bit integer $N$ in time polynomial in $n$, which would break RSA encryption. Running it at a cryptographically relevant size ($n = 2048$) requires a fault-tolerant quantum computer: physical qubits are noisy, so information is stored in **logical qubits** protected by a quantum error-correcting code, and the computation is executed as a long sequence of error-correction cycles.

Several papers estimate the resources such a computation needs. Each makes its own assumptions about the hardware — typically a uniform physical error rate of $10^{-3}$ and a fixed cycle time. The question the Digital Twin answers is:

> *If we take the hardware parameters that have actually been demonstrated and published, and plug them into the architecture of a published Shor estimate, how many physical qubits and how much time would factoring require — and what would be the limiting factor?*

The twin is called **hypothetical** because its parameters may come from different experiments: each value was demonstrated, but not necessarily together on one device. The site always shows the source of every value.

### 1.1 What the twin is not

- It is **not a quantum simulation**. No quantum state is evolved; no circuit is run in a simulator.
- It does **not invent hardware values**. Values come from the databases, from the reference paper's own stated assumption, or from a manual entry that the site labels as hypothetical.
- It does **not extend a paper beyond what the paper states**. Where a paper gives only results (no formulas), or gives a dependence only as a plot, the twin implements only the part that can be reproduced and marks the model as *partial*.

## 2. Data sources

### 2.1 Hardware parameters

For a chosen platform $\mathcal{P}$, the twin collects candidate values of the following parameters:

| Symbol | Parameter | Unit | Better |
|---|---|---|---|
| $F_{2Q}$ | Two-qubit gate fidelity | % | higher |
| $F_{RO}$ | Readout fidelity | % | higher |
| $t_{1Q}$ | Single-qubit gate time | µs | shorter |
| $t_{2Q}$ | Two-qubit gate time | µs | shorter |
| $t_{RO}$ | Readout time | µs | shorter |
| $t_{tr}$ | Transport (atom/ion move) time | µs | shorter |
| $T_2$ | Coherence time (Hahn echo, CPMG or Ramsey) | µs | longer |

Candidates are read from two sources: the platform's hardware database (e.g. `Neutral Atoms.xlsx`) and the **Experimental** rows of `Algorithms & Noise.xlsx` for the same platform (device parameters measured while running an algorithm). For each cell:

1. The first number in the cell is read and converted to the parameter's unit.
2. A fidelity written as a fraction ($v \le 1$) is converted to percent. Fidelities outside $50\% \le F < 100\%$ are discarded, because they cannot be read reliably from the cell text.
3. The reliability score $S$ recorded in the cell (flags F1–F4, total out of 10) is kept.
4. A value is counted once per paper (duplicates of the same value from the same paper are removed).

**Default choice.** The default value of each parameter is the *best reported value* among candidates with reliability score $S \ge 5$ (highest fidelity or coherence, shortest time). If no candidate has $S \ge 5$, all candidates are considered. The user can override every parameter with any other database value, with the reference paper's own assumption, or with a manual (hypothetical) value.

### 2.2 Largest demonstrated device

To put the result in context, the twin reports the ratio

$$
R = \frac{Q_{\text{phys, required}}}{Q_{\text{phys, demonstrated}}}
$$

where $Q_{\text{phys, demonstrated}}$ is the largest *Physical Qubit Count* among Experimental rows of `Algorithms & Noise.xlsx` for the platform.

### 2.3 Reference papers

| Platform | Reference paper | arXiv | Model |
|---|---|---|---|
| Superconducting circuits | Gidney & Ekerå (2021), *How to factor 2048 bit RSA integers in 8 hours using 20 million noisy qubits* | 1905.09749 | full |
| Trapped ions | Lekitsch et al. (2016), *Blueprint for a microwave trapped-ion quantum computer* | 1508.00420 | partial |
| Trapped ions | Beckman et al. (1996), *Efficient networks for quantum factoring* | quant-ph/9602016 | full (no error correction) |
| Neutral atoms | Zhou et al. (2025), *Resource Analysis of Low-Overhead Transversal Architectures for Reconfigurable Atom Arrays* | 2505.15907 | full |
| Neutral atoms | Cain et al. (2026), *Shor's algorithm is possible with as few as 10,000 reconfigurable atomic qubits* | 2603.28627 | partial |

All five are Theoretical-estimate rows of `Algorithms & Noise.xlsx`. Photonics is not included in the twin: its error model (photon loss, indistinguishability, detector efficiency) does not map onto the gate-based parameters above.

## 3. Common building blocks

### 3.1 Physical error rate

The surface-code calculations use a single physical error rate $p$. By default it is the two-qubit gate error, which is the dominant error in all platforms:

$$
p = 1 - \frac{F_{2Q}}{100}.
$$

An optional *worst-of* mode takes the larger of the two-qubit gate error and the readout error:

$$
p = \max\!\left(1 - \frac{F_{2Q}}{100},\; 1 - \frac{F_{RO}}{100}\right).
$$

### 3.2 Logical error rate of the surface code

Below a threshold error rate $p_{\text{th}}$, the surface code suppresses errors exponentially in the code distance $d$. The standard form used by both full surface-code references is

$$
p_L(p, d) = C \left(\frac{p}{p_{\text{th}}}\right)^{\frac{d+1}{2}}, \qquad C = 0.1,\; p_{\text{th}} = 1\%,
$$

which is the logical error **per logical qubit per error-correction cycle**. Gidney & Ekerå (Sec. 2.13) use $p_L = 10^{-\lceil d/2 + 1\rceil}$ at $p = 10^{-3}$, which is exactly this expression for odd $d$; their Sec. 2.16 states the threshold of about 1% and the suppression by a factor $p_{\text{th}}/p$ for every increase of $d$ by 2. Zhou et al. (Eq. 2) use the same form with $C = 0.1$.

If $p \ge p_{\text{th}}$, increasing $d$ makes the logical error **worse**, and error correction cannot work. The twin then reports the configuration as *not feasible*.

### 3.3 Choosing the code distance

The reference papers do not express $d$ as a closed-form function of the hardware. The twin chooses it with an **error budget** $\varepsilon$ — the allowed probability that the run fails because of a logical error:

$$
d^\star = \min\left\{ d \text{ odd} \;:\; p_L(p,d)\cdot Q_L \cdot N_{\text{cyc}} \le \varepsilon \right\},
$$

where $Q_L$ is the number of logical qubits (or code patches) and $N_{\text{cyc}}$ is the number of error-correction cycles in the run. The product is the expected number of logical errors in the whole computation. The default budget is $\varepsilon = 10\%$ (a 90% success probability, the value used by Cain et al. 2026). This rule is a **model assumption**: it is the simplest rule consistent with the papers, but the papers themselves optimise $d$ with additional considerations (see the validation sections).

### 3.4 Composing the error-correction cycle from hardware times

The reference papers assume a cycle time (1 µs, 125 µs, 1 ms) rather than computing it. To connect the cycle to measured hardware, the twin builds one syndrome-extraction round from its operations. A surface-code stabiliser measurement needs four two-qubit gates (each ancilla interacts with its four data neighbours) followed by a measurement of the ancillas. The precise composition depends on the architecture and is stated in each model section below; it is always a **model assumption** and is validated by checking that the paper's own hardware values reproduce the paper's cycle time.

### 3.5 Units and presentation

All times are handled in microseconds. The runtime $T$ is converted to the most readable unit (seconds to years). Qubit counts are shown in millions or billions. The *limiting factor* is the largest contribution to the cycle time (or, for Gidney & Ekerå, to the time of one arithmetic step).

## 4. Superconducting circuits — Gidney & Ekerå (2021)

### 4.1 Architecture

A planar grid of surface-code patches operated with lattice surgery. The modular exponentiation is computed with **windowed arithmetic**: the exponent is processed in windows of $c_{\text{exp}}$ bits and the multiplication in windows of $c_{\text{mul}}$ bits, so that each step is a table **lookup** followed by an **addition**. Additions use *oblivious carry runways* (separation $c_{\text{sep}}$, padding $c_{\text{pad}}$) so that carries do not propagate across the whole register. The Ekerå–Håstad variant of Shor reduces the exponent length to $n_e$.

### 4.2 Formulas (all from the paper)

Exponent length (Table 3 header):

$$
n_e = 3\left(\frac{n}{2} - 1\right) - 40.
$$

Runway padding (Sec. 2.9) and separation (Table 3):

$$
c_{\text{pad}} = 2\log_2 n + \log_2 n_e + 10, \qquad c_{\text{sep}} = 1024.
$$

Number of lookup-additions (Eq. 1):

$$
N_{\text{LA}} = \frac{2\, n\, n_e}{c_{\text{exp}}\, c_{\text{mul}}}\cdot\frac{c_{\text{sep}} + 1}{c_{\text{sep}}},
$$

with $c_{\text{exp}} = c_{\text{mul}} = 5$ for $n \le 2048$ and $c_{\text{mul}} = 4$ for $n \ge 3072$ (Table 3).

Time of one lookup-addition (Sec. 2.11). The lookup is limited by code depth, the addition by the classical reaction time $t_r$ (measurement → decoding → feed-forward):

$$
t_{\text{lookup}} = t_{\text{cyc}}\cdot\frac{d}{2}\cdot 2^{\,c_{\text{exp}} + c_{\text{mul}}}, \qquad
t_{\text{add}} = 2\,(c_{\text{sep}} + c_{\text{pad}})\, t_r, \qquad
t_{\text{other}} \approx 1\ \text{ms}\cdot\frac{t_{\text{cyc}}}{1\ \mu\text{s}}.
$$

Runtime of one run (Eq. 5):

$$
T = N_{\text{LA}}\,\big(t_{\text{lookup}} + t_{\text{add}} + t_{\text{other}}\big), \qquad N_{\text{cyc}} = T / t_{\text{cyc}}.
$$

Layout (Sec. 2.10, 2.14): $Q_L = 113\,(n/1024) \times 63$ logical qubits, each a lattice-surgery patch of $2(d+1)^2$ physical qubits:

$$
Q_{\text{phys}} = Q_L \cdot 2(d+1)^2.
$$

Topological error (Sec. 2.13) — 75% of the grid holds data (the rest is magic-state distillation):

$$
P_{\text{topo}} = p_L(p,d)\cdot 0.75\, Q_L\cdot N_{\text{cyc}}.
$$

### 4.3 Twin assumptions

- **Cycle time** (model assumption): one syndrome round of 2 single-qubit gates (Hadamards on X-type ancillas), 4 two-qubit gates and one readout,
  $$ t_{\text{cyc}} = 2\,t_{1Q} + 4\,t_{2Q} + t_{RO}. $$
  The round structure is the one described in the Blueprint paper (Sec. "surface code").
- **Reaction time** $t_r = 10$ µs (paper's abstract). It is a property of the classical control system, not a qubit parameter, so it is not in the hardware database; the user can change it.
- **Code distance**: smallest odd $d \in [25, 51]$ (the paper's search range, Sec. 3.1) with $P_{\text{topo}} \le \varepsilon$.
- The distillation factories are not re-designed; the layout per 1024 bits is kept.

### 4.4 Validation

With the paper's own assumptions ($p = 10^{-3}$, $t_{\text{cyc}} = 1$ µs, $t_r = 10$ µs) and the code distance of each row of Table 3:

| Quantity | Paper | Twin | Difference |
|---|---|---|---|
| Runtime, $n=1024$, $d=27$ | 1.3 h | 1.23 h | −6% |
| Runtime, $n=2048$, $d=27$ | 5.1 h | 4.99 h | −2% |
| Runtime, $n=3072$, $d=29$ | 12 h | 11.6 h | −3% |
| Runtime, $n=4096$, $d=31$ | 22 h | 21.1 h | −4% |
| Physical qubits, $n=1024$ | 9.7 M | 11.2 M | +15% |
| Physical qubits, $n=2048$ | 20 M | 22.3 M | +12% |
| Physical qubits, $n=3072$ | 38 M | 38.4 M | +1% |
| Physical qubits, $n=4096$ | 55 M | 58.3 M | +6% |
| Time per lookup-addition, $n=2048$ | ≈ 37 ms | 36.2 ms | −2% |
| Physical qubits, hand calculation (Sec. 2.14) | ≈ 23 M | 22.3 M | −3% |

For $n = 2048$ the intermediate values are $n_e = 3029$, $c_{\text{pad}} = 43.6$, $N_{\text{LA}} = 496{,}756$, $Q_L = 14{,}238$, $t_{\text{lookup}} = 13.8$ ms, $t_{\text{add}} = 21.4$ ms. The runtimes agree within a few percent. The qubit counts are slightly higher because the twin uses the paper's simple layout (the same layout as the authors' own hand estimate of ≈23 M), while Table 3 comes from the authors' optimisation script, which also shrinks the distillation factories. The title's "8 hours" is the expected time *including retries*; the twin reports one run.

With $\varepsilon = 10\%$ the twin's rule selects $d = 29$ at the paper's assumptions (at $d = 27$ the topological term alone is 19%), whereas the paper accepts a higher retry risk (31% in Table 3 for $n = 2048$) in exchange for a smaller machine. The difference comes from the budget, not from the formulas.

## 5. Neutral atoms — Zhou et al. (2025)

### 5.1 Architecture

Reconfigurable atom arrays with **transversal** logical gates: a logical CNOT between two surface-code blocks is a set of physical CNOTs between corresponding atoms, after which a single syndrome round suffices. Atoms are physically moved between blocks. The algorithm is the same windowed-arithmetic Ekerå–Håstad circuit as in Section 4.

### 5.2 Numbers taken from the paper

| Quantity | Value | Location |
|---|---|---|
| Result for RSA-2048 | 19 M qubits, 5.6 days, 1 ms cycle | abstract |
| Code distance | $d = 27$ | Table II |
| Lookup-additions | $1.07\times 10^6$; lookup 0.17 s, addition 0.28 s | Sec. IV.2 |
| $C$, $p_{\text{th}}$, $\alpha$ | 0.1, 1%, 1/6 | Sec. III.4 |
| Timescales | gate 1 µs, measure 500 µs, decode 500 µs, move ≈ 500 µs | Table I, Sec. IV.2 |
| Atoms per block | $d^2$ data + $d^2 - 1$ ancilla | Sec. II.3 |

### 5.3 Formulas

Logical error per transversal CNOT (Eq. 4, with $x = 1$ syndrome round per gate):

$$
p_L(p,d) = 2C\left(\frac{(\alpha x + 1)\,p}{p_{\text{th}}}\right)^{\frac{d+1}{2}},
$$

which defines an **effective threshold**

$$
p_{\text{th,eff}} = \frac{p_{\text{th}}}{\alpha + 1} = \frac{1\%}{7/6} \approx 0.857\%.
$$

Cycles per lookup-addition (derived from Sec. IV.2):

$$
k = \frac{0.17\ \text{s} + 0.28\ \text{s}}{1\ \text{ms}} = 450.
$$

Because gates are transversal, $k$ does not depend on $d$ (Sec. II.4). Number of operations and cycles for an $n$-bit modulus:

$$
N_{\text{LA}}(n) = 1.07\times 10^{6}\left(\frac{n}{2048}\right)^{3}, \qquad N_{\text{cyc}} = k\, N_{\text{LA}}(n), \qquad T = N_{\text{cyc}}\, t_{\text{cyc}}.
$$

Number of logical patches, derived from the paper's result ($19\times 10^6$ qubits at $d = 27$, $2d^2 - 1$ atoms per block):

$$
Q_L(n) = \frac{19\times 10^{6}}{2\cdot 27^{2} - 1}\cdot\frac{n}{2048} \approx 13{,}040\cdot\frac{n}{2048}.
$$

Physical qubits:

$$
Q_{\text{phys}} = Q_L \,(2d^2 - 1).
$$

### 5.4 Twin assumptions

- **Cycle time** (model assumption): four two-qubit gates, one atom move, and the longer of readout and decoding (decoding of a round overlaps the readout of the next):
  $$ t_{\text{cyc}} = 4\,t_{2Q} + t_{tr} + \max(t_{RO},\, t_{\text{dec}}). $$
  With Table I values: $4\cdot 1 + 500 + \max(500, 500) = 1004$ µs ≈ 1 ms, matching the paper.
- **Decoding time** $t_{\text{dec}} = 500$ µs (Table I) is a classical-computer parameter, adjustable by the user.
- **Code distance**: $d^\star$ of Section 3.3 with $Q_L(n)$ and $N_{\text{cyc}}$ above.
- **Problem size** $n \ne 2048$ is an **extrapolation**: Shor's circuit is $O(n^3)$ in operations (Sec. III.2) and the register size is linear in $n$.
- Not modelled: idle errors (the paper assumes 10 s coherence), atom loss, the qubit-versus-time trade-off shown only in Fig. 14d.

### 5.5 Validation

| Quantity | Paper | Twin | Difference |
|---|---|---|---|
| QEC cycle | 1 ms | 1.004 ms | +0.4% |
| Runtime | 5.6 days | 5.6 days | 0% |
| Physical qubits ($d = 27$) | 19 M | 19.0 M | 0% |
| $d$ chosen with $\varepsilon = 10\%$ | 27 | 29 | +2 |
| Physical qubits with that $d$ | 19 M | 21.9 M | +15% |

At $d = 27$ the twin expects $p_L\, Q_L\, N_{\text{cyc}} = 0.109$ logical errors over the run, just above the 10% budget, so it selects $d = 29$ (0.013 expected errors). The paper does not state its budget and sums errors per gadget, so the twin is slightly conservative. The check is partly circular — $N_{\text{LA}}$ and $Q_L$ come from this paper — so it confirms the cycle-time and error/code-distance parts of the model.

## 6. Neutral atoms — Cain et al. (2026) — partial model

### 6.1 Architecture

High-rate quantum LDPC codes on reconfigurable atoms: lifted-product (LP) or bivariate-bicycle (BB) codes as the processor, and LP codes as memory. The computation is a Pauli-based computation in which Toffoli gates are executed one after another, each taking $\tau_{\text{Toff}}$ error-correction cycles. The circuit is the RSA-2048 circuit of Gidney & Ekerå.

### 6.2 Formulas

From the paper (p. 4–5 and Fig. 3):

$$
N_{\text{Toff}} = 6.5\times 10^{9}, \qquad d = 20, \qquad
\tau_{\text{Toff}} = \kappa\cdot\frac{2d}{3}, \quad \kappa = \begin{cases} 10 & \text{balanced} \\ 43 & \text{space-efficient} \end{cases}
$$

$$
T = N_{\text{Toff}}\;\tau_{\text{Toff}}\; t_{\text{cyc}}.
$$

Physical qubits are taken from the paper for each architecture (no formula is given): 9,739 / 11,961 (space-efficient / balanced, lp20 memory) and 11,033 / 13,255 (lp24 memory).

### 6.3 Fidelity

The dependence of the logical error on $p$ is given only as a plot (Fig. 2a). Values read off plots are not used in this project, so the twin **does not** credit or penalise fidelity continuously. It only compares $p$ with the paper's stated requirement: ECC-256 needs $p = 0.093\%$, and RSA-2048 needs a "slightly reduced" rate. If $p \ge 0.093\%$ the result is flagged as outside the paper's validity.

### 6.4 Cycle time

Either the paper's 1 ms, or the same composition as Section 5.4 built from database values (model assumption).

### 6.5 Validation

| Quantity | Paper | Twin | Difference |
|---|---|---|---|
| Runtime, balanced | $1.0\times 10^4$ days | 10,031 days | 0% |
| Runtime, space-efficient | $4.3\times 10^4$ days | 43,133 days | 0% |
| Physical qubits (balanced, lp24) | 13,255 | 13,255 | taken from paper |

## 7. Trapped ions — Lekitsch et al. (2016, Blueprint) — partial model

### 7.1 Architecture

Microwave-driven trapped ions in modules connected by ion shuttling; surface code with defect braiding (following Fowler et al. 2012). The paper gives results but not the underlying formulas.

### 7.2 Numbers taken from the paper

| Quantity | Value |
|---|---|
| Runtime, 2048-bit | ≈ 110 days |
| Runtime, 1024-bit | ≈ 14 days |
| Physical qubits | $10^9$ ions (about the same for both sizes) |
| Single-qubit gate time | 2.5 µs |
| Measurement time | 25 µs |
| Error-correction cycle | ≈ 125 µs, including shuttling and two-qubit gates |
| Physical error rate | 0.1% |

### 7.3 Formulas

The cycle is decomposed into single-qubit gates, readout, and the remaining block $t_{\text{block}}$ of shuttling plus two-qubit gates:

$$
t_{\text{cyc}} = 2\,t_{1Q} + t_{RO} + t_{\text{block}}, \qquad
t_{\text{block}}^{\text{paper}} = 125 - 25 - 2\cdot 2.5 = 95\ \mu\text{s}.
$$

Alternatively $t_{\text{block}} = 4\,t_{2Q}$ from the database; since the database has no ion-transport time, this is a lower bound.

Runtime, assuming the logical algorithm is a fixed number of cycles and scales as $n^3$:

$$
T(n) = 110\ \text{days}\cdot\frac{t_{\text{cyc}}}{125\ \mu\text{s}}\cdot\left(\frac{n}{2048}\right)^{3},
\qquad Q_{\text{phys}} = 10^{9}.
$$

### 7.4 Fidelity

Results exist only for $p = 0.1\%$. If $p > 0.1\%$ the result is flagged as outside the paper's validity. A lower $p$ is not credited: the paper mentions ≈10 days with $3\times 10^6$ ions at 0.01%, but together with other architectural changes, so the effect of fidelity alone cannot be separated.

### 7.5 Validation

| Quantity | Paper | Twin | Difference |
|---|---|---|---|
| Cycle time | ≈ 125 µs | 125 µs | 0% |
| Runtime, 2048-bit | ≈ 110 days | 110 days | by construction |
| Runtime, 1024-bit | ≈ 14 days | 13.8 days | −2% |

The independent check is the 1024-bit runtime: the $n^3$ scaling, applied to the paper's 2048-bit result, reproduces the paper's own 1024-bit result.

## 8. Trapped ions — Beckman et al. (1996) — no error correction

### 8.1 Architecture

A linear ion trap with Cirac–Zoller gates running Shor's algorithm directly on physical qubits, **without** error correction.

### 8.2 Formulas (abstract and introduction)

For a $K$-bit number:

$$
Q_{\text{phys}} = 5K + 1, \qquad N_{\text{gates}} \approx 72\,K^{3}, \qquad N_{\text{pulses}} \approx 396\,K^{3}.
$$

Twin assumptions: one laser pulse lasts one single-qubit gate time, and every gate must succeed:

$$
T = N_{\text{pulses}}\; t_{1Q}, \qquad
P_{\text{success}} \approx \left(1 - p\right)^{N_{\text{gates}}} \approx e^{-N_{\text{gates}}\, p}.
$$

The runtime is also compared with the coherence time $T_2$ from the database.

### 8.3 Validation

| Quantity | Paper | Twin | Difference |
|---|---|---|---|
| Ions, $K = 432$ | ≈ 2160 | 2,161 | 0% |
| Laser pulses, $K = 432$ | ≈ $3\times 10^{10}$ | $3.19\times 10^{10}$ | +6% |

At the paper's upper speed of $10^4$ operations per second ($t_{1Q} = 100$ µs) the twin gives 37 days. With any realistic $p$, $P_{\text{success}}$ is astronomically small — which is the paper's own conclusion that factoring large numbers requires error correction.

## 9. What-If analysis and sweeps

The *What-If* tab changes **one** input $x$ (a hardware parameter, a model setting or $n$) and recomputes the same model, reporting the ratios

$$
\frac{Q_{\text{phys}}(x')}{Q_{\text{phys}}(x)}, \qquad \frac{T(x')}{T(x)}.
$$

Sweeps evaluate the model over a range of $x$. Fidelities are swept on a logarithmic axis of the error $100\% - F$, from 0.002% to 1.5%. Times are swept from $x/100$ to $10x$. Points that are not feasible are omitted. Characteristic features:

- **Steps** in the qubit curve versus fidelity are code-distance steps ($d \to d+2$).
- In the surface-code models the **runtime does not depend on fidelity**, except through $d$ in Gidney & Ekerå (the lookup time is proportional to $d$).
- Below threshold, the qubit count diverges as $p \to p_{\text{th}}$, since the required $d$ grows like $\ln(\varepsilon / Q_L N_{\text{cyc}} C) / \ln(p/p_{\text{th}})$.

## 10. Limitations

1. **Hypothetical combination.** Parameters from different experiments may not be simultaneously achievable on one device (e.g. the fastest gate and the highest fidelity are often in different papers).
2. **Single error rate.** Real devices have different error rates for different operations, crosstalk, leakage and loss; the surface-code formula uses one effective $p$.
3. **Cycle-time compositions** are model assumptions, validated only at the paper's own values.
4. **Code-distance rule.** The budget $\varepsilon$ is a modelling choice; papers use different success criteria.
5. **Partial models** (Cain 2026, Blueprint 2016) cannot reflect a change of fidelity because their papers do not give the dependence in a usable form.
6. **Classical control** (decoding and reaction times) is treated as an adjustable parameter, not a measured hardware value.
7. **Database quality.** Only the first number of each cell is used, and values with reliability score below 5 are excluded from the defaults.

## 11. Summary

The Digital Twin turns published hardware measurements into Shor resource estimates by re-using the architecture of published estimates. Each of the five reference calculations reproduces its paper's own results to within a few percent (or exactly, where values are taken directly from the paper), and every deviation is explained. The twin's main value is comparative: it shows how far measured hardware is from what a given architecture needs, which parameter limits the runtime, and how sensitive the result is to each parameter.

## References

Bibliographic details as recorded in `Algorithms & Noise.xlsx`.

1. C. Gidney, M. Ekerå, *How to factor 2048 bit RSA integers in 8 hours using 20 million noisy qubits*, Quantum (2021). arXiv:1905.09749.
2. B. Lekitsch, S. Weidt, A. G. Fowler, K. Mølmer, S. J. Devitt, Ch. Wunderlich, W. K. Hensinger, *Blueprint for a microwave trapped-ion quantum computer*, Science Advances (2016). arXiv:1508.00420.
3. D. Beckman, A. N. Chari, S. Devabhaktuni, J. Preskill, *Efficient networks for quantum factoring*, Physical Review A (1996). arXiv:quant-ph/9602016.
4. H. Zhou, C. Duckering, C. Zhao, D. Bluvstein, M. Cain, A. Kubica, S.-T. Wang, M. D. Lukin, *Resource Analysis of Low-Overhead Transversal Architectures for Reconfigurable Atom Arrays*, arXiv (2025). arXiv:2505.15907.
5. M. Cain, Q. Xu, R. King, L. R. B. Picard, H. Levine, M. Endres, J. Preskill, H.-Y. Huang, D. Bluvstein, *Shor's algorithm is possible with as few as 10,000 reconfigurable atomic qubits*, arXiv (2026). arXiv:2603.28627.
