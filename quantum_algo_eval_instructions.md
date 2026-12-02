# Algorithms & Noise Evaluation — Skill Instructions

---

## 1. Purpose

This skill receives a scientific paper as a PDF file and records it as **one row** in **`Algorithms & Noise.xlsx`** (one sheet). The database supplies the data the **Digital Twin** needs — estimating how many qubits and how much time Shor's algorithm needs on each platform — and lets the platforms be compared.

A row holds, for one paper:
- the hardware and noise parameters of the device (the same columns as the original hardware databases) plus the device's qubit count;
- three photonic noise parameters (photonics only);
- the algorithm resources the paper reports (algorithm, problem size, qubits required, runtime).

This skill is the companion of the hardware-characterization skill (`quantum-eval`, instructions in `quantum_eval_instructions.md`). It does **not** replace it and does **not** write to the four platform databases.

> ## ⚠️ RULE ZERO — ONLY WHAT THIS PDF SHOWS
>
> **Every value in the row — including Title, Authors, Institution, Year and Platform — must be read from the PDF you were given. Nothing else.**
>
> - **Never use your own general knowledge.** Not about the paper (where or when it was published, its journal, a later version), not about the platform, not "typical" values. Even if you are sure you know the answer, if it is not written in this PDF, the cell stays **empty**.
> - **Never use other sources:** other papers, the web, earlier conversations, or values you remember from another paper.
> - **Never calculate a value.** No unit conversions that change the quantity (e.g. a rate in s⁻¹ is not converted to a time), no 2^k, no 1 − F, no averages, no reading numbers off a plot. The only allowed changes are writing the same number in the column's format (e.g. `0.995` → `99.5%`).
> - **Numbers that appear only in a figure** (axis ticks, bar heights, curve positions) are not data — leave the cell empty.
> - In the review table, for every value, say **where in the PDF** it was found (page, section, table, figure caption).
>
> When in doubt: **empty, and explain in the review table.**

---

## 2. Database File

`/Users/romimarcu/שנה ד סמסטר ב/project -Sivan - claude/Final/Algorithms & Noise.xlsx`

Columns are read dynamically from row 1. If the file is not on this computer, use the column list in §6.

---

## 3. Step 0 — Source Admissibility

**Admissible:** peer-reviewed journal articles, arXiv preprints, full conference papers with proceedings, technical whitepapers that contain a methodology section, technical reports from research institutions or government labs, doctoral or master's theses.

**Excluded unconditionally:** social-media posts (LinkedIn, X, Facebook, Reddit…), personal blogs and self-published content (Medium, Substack…), press releases, science journalism and news/commentary (Nature News, MIT Technology Review…), marketing material or datasheets without a methodology, patents, conference abstracts without a full paper, Wikipedia, and video/podcast content (YouTube, recorded talks) without a written primary document.

**Redirect rule:** if an excluded source links to an admissible source, evaluate the linked source instead, from the beginning.

If the source is excluded → stop and report "Source not admissible: <type>". Nothing is written.

---

## 3a. Step 0.5 — Is the Paper Already in the Hardware Databases?

Before analyzing anything, check (read-only) whether `quantum-eval` already analyzed this paper:

`python3 "/Users/romimarcu/שנה ד סמסטר ב/project -Sivan - claude/Final/find_in_hardware_db.py" "<paper title>" "<arXiv id, DOI or URL if known>"`

- **NOT FOUND** → normal mode: continue with all steps below.
- **FOUND** → **linked mode.** The paper's hardware and photonic values (§6.2 and §6.4) are already recorded in that platform's database and are **not analyzed again**. In this paper's `Experimental` row:
  - use the **platform of the match** and its **exact title** (the website joins the two rows by title);
  - leave all §6.2 and §6.4 columns **empty** (the writer refuses to write them);
  - analyze and fill **only** the columns the hardware database does not have: `Data Type`, `Physical Qubit Count` (§6.3) and the algorithm columns (§6.5);
  - in the review table, show the linked values read-only, with "linked from <Platform>.xlsx, row N", so the user sees the full picture.

  A `Theoretical estimate` or `Simulation` row from the same paper (§4) is unaffected by linking and is filled normally.

---

## 4. Step 1 — Data Type and Platform

**Data Type** — exactly one of:
| Value | When |
|---|---|
| `Experimental` | The paper reports its own measurements on a physical quantum device (with or without running an algorithm on it). |
| `Theoretical estimate` | The paper calculates the resources an algorithm needs (qubits, runtime) under stated assumptions, without running it on hardware at that scale. |
| `Simulation` | The paper numerically simulates how well an algorithm performs on a modeled platform (e.g. success probability under noise), without running it on hardware and without a resource estimate. |

A paper that does several of these (e.g. measures a device and then estimates what a scaled-up version of it would need) → one row per Data Type.

**Experimental vs. Simulation — how to tell.** In an experiment, real qubits (atoms, ions, circuits, photons) exist in a lab and the noise values are *results* measured on them. In a simulation, a classical computer solves equations that model the qubits; nothing physical exists, the noise values are *inputs* chosen by the authors, and the "measurements" are computed. Signs of a simulation: "we simulate", "numerical simulations", "Monte Carlo", "trajectories", "we assume that the experimentalist…". Phrases such as "realistic experimental parameters" or "under realistic experimental conditions" do **not** make a paper Experimental — they describe assumed inputs. Experiments of *other* papers that this paper only cites do not make it Experimental either.

**Platform** — one of `Superconducting Circuits`, `Trapped Ions`, `Neutral Atoms`, `Photonics` (keyword lists in `quantum_eval_instructions.md` §3, plus the overall context). For a `Theoretical estimate` or `Simulation` only, `Generic` is allowed when no specific platform is modeled. Several platforms → one row per platform.

---

## 5. Step 2 — Paper-Level Gates

If any one fails, stop — do not write anything.

| Gate | `Experimental` | `Theoretical estimate` | `Simulation` |
|---|---|---|---|
| **1. Original work** | Own measurements on a physical device. Reviews fail. | Own resource calculation for a stated problem size. Reviews that only quote other estimates fail. | Own simulation of the algorithm for a stated problem size. Reviews fail. |
| **2. Platform** | Identified unambiguously. | Identified, or `Generic`. | Identified, or `Generic`. |
| **3. Sufficient detail** | How the measurements were performed is described. | The assumptions behind the estimate (error rate, error-correction code, cycle time…) are stated. | The simulation method and the noise / hardware parameters used are stated. |

---

## 6. Step 3 — The Columns

**One row per algorithm** (per Data Type and platform). A paper that runs or estimates two algorithms → two rows; each row has its own algorithm columns, and the hardware columns (or the link to the hardware database) are the same on both. A paper with no algorithm → one row with the algorithm columns empty.

Every value must come from **this paper**, for **its own device** (for `Experimental`), **its own estimate** (for `Theoretical estimate`) or **its own simulation** (for `Simulation`). A number quoted from another paper is left empty. Leave a cell **empty** if the paper does not state it.

**Dry data — numbers and units only.** Every cell except Algorithm, Platform and Data Type holds **one number and its unit** — no words, notes or explanations. The website compares these numbers directly.
- Scored cells: `value ± uncertainty unit (F1,F2,F3,F4,total)` — e.g. `99.5 ± 0.1% (0,0,0,0,10)`, `3.5 ms (0,0,0,0,10)`. The score parenthesis is the only allowed addition.
- Not-scored cells: `value unit` — e.g. `49`, `2048 bits`, `8 hours`.
- `~` before a number marks an approximate value; that is the only allowed symbol.
- If the paper gives several values for the same cell, apply the selection rule of that column below; never list several values in one cell.

### 6.1 Metadata
`Paper Title, Authors, Research Group / Institution, Journal, Year, URL, Platform, Data Type` — all copied from the PDF (Rule Zero). Journal and URL are left empty; the user fills them in.

**Year** — the publication date printed on the **first page of this PDF**, in this order:
1. **arXiv PDF:** the date in the arXiv stamp on the left margin of page 1, e.g. `arXiv:2112.14589v3 [quant-ph] 11 Feb 2022` → `2022`; `arXiv:1512.05588v1 [quant-ph] 17 Dec 2015` → `2015`.
2. **Journal PDF:** the "Published" date printed on page 1 (e.g. `Published: 23 March 2022` → `2022`); if page 1 has no "Published" line, the year in the journal citation line at the bottom of page 1 (e.g. `Scientific Reports | (2026) 16:2719` → `2026`).
3. Only if neither exists: the `Dated:` line under the authors.

Do **not** use: the digits of the arXiv number itself (`2112.…` is an ID, not a date), years that appear in the reference list, or your own knowledge of where/when the paper was published. If page 1 shows two different years, use the one picked by the order above and mention both in the review table.

### 6.2 Hardware and noise (scored) — same columns as the original hardware databases

`T₁`, `T₂* (Ramsey)`, `T₂ (Hahn Echo)`, `T₂ (CPMG)`, `Single-Qubit Gate Fidelity`, `Single-Qubit Gate Time`, `Two-Qubit Gate Fidelity`, `Two-Qubit Gate Time`, `Readout Fidelity`, `Readout Time`, `Transport Time`.

Definitions, valid units (Gate 4) and valid measurement protocols (Gate 5) are **exactly those of `quantum_eval_instructions.md` §5.2**. A value that fails Gate 4 or Gate 5 is left empty.

**Selection rule — typical value first:** the Digital Twin needs values typical of the whole device. If the paper gives a median or mean over the device, write that. Otherwise write the single reported value (e.g. the best pair). Never compute a mean yourself. For fidelities, write the raw value if both raw and corrected are given. For T₂ (CPMG), write the value of the main decoupling sequence the paper reports. Mention in the review table (not in the cell) which value was chosen and why.

**Photonics:** T₁/T₂, gate times and Transport Time normally do not apply; leave them empty rather than filling them with an analogous quantity.

### 6.3 Physical Qubit Count (not scored) — and where each qubit number goes

There are three qubit columns:

| Column | Meaning | When it is filled |
|---|---|---|
| **Physical Qubit Count** | The size of a **real device** that was measured | **Only in `Experimental` rows**: the number of working qubits of the device in this experiment (photons for Photonics). Always empty in `Theoretical estimate` and `Simulation` rows — there is no real device. |
| **Logical Qubits Required** | The logical qubits an algorithm **needs**, as a resource requirement | **Only when the paper explicitly calculates and presents resource requirements** — typically a resource estimate with error correction (e.g. "6189 logical qubits"). Otherwise empty. |
| **Physical Qubits Required** | The real qubits **needed** to run it, including error-correction overhead | **Only when the paper explicitly calculates and presents resource requirements** (e.g. "20 million noisy qubits"). Otherwise empty. |

A register size that only describes the system used in a simulation or a small experiment (e.g. "up to k = 4 atoms") is **not** a resource requirement: it goes in **Problem Size** (in the algorithm's unit), and the two "Required" columns stay empty.

Do not fill these columns by your own reasoning:
- **Logical** means error-corrected. If the paper uses no error correction, `Logical Qubits Required` is empty — never write "logical = physical because there is no error correction".
- Never copy the register size (or register + ancilla) into the "Required" columns. If the paper only says the algorithm uses "k (or k+1)" qubits, it does not present a requirement, and choosing one of the numbers would be your interpretation.
- Never count qubits of a device that the paper only cites from other work.

If the paper describes several configurations, use the **first / main** configuration the paper presents, and say so in the review table.

All three are integers written in full (`49`, `6189`, `20000000`), and each must be written as a number in the PDF (Rule Zero).

### 6.4 Photonic noise (scored, Photonics only)

| Column | Meaning | Unit (Gate 4) | How it must be obtained (Gate 5) |
|---|---|---|---|
| **Photon Loss** | How much light is lost from source to detector | dB, end-to-end (source to detector). A loss given only per component (e.g. per beam splitter) is left empty | A measured end-to-end transmission or loss |
| **HOM Visibility** | How identical the photons are | % | Hong-Ou-Mandel two-photon interference |
| **Detector Efficiency** | How many arriving photons the detector registers | % | Stated for the detectors used in the experiment |

### 6.5 Algorithm resources (not scored)

| Column | Meaning | Format |
|---|---|---|
| **Algorithm** | Which algorithm | Exactly one of the **five approved algorithms**: `Shor`, `QAOA`, `VQE`, `Grover`, `QPE` — nothing else |
| **Problem Size** | How big the problem is | Number + the unit fixed for the algorithm: Shor → `bits` (of the number factored, e.g. `2048 bits`); QAOA → `nodes` (of the graph); QPE → `bits` (of phase precision = measurement-register qubits); Grover → `qubits` (of the search register only — ancilla qubits are not counted; never `items`, since 2^k is a calculation); VQE → `qubits` |
| **Logical Qubits Required** | See §6.3 | Integer, e.g. `6189` |
| **Physical Qubits Required** | See §6.3 | Integer written in full, e.g. `20000000` |
| **Runtime** | How long the computation takes | Number + one of `µs`, `ms`, `s`, `hours`, `days`, `years` — the unit the paper uses (never convert), e.g. `8 hours`, `1100 µs`, `2.15 years` |

**Only the five approved algorithms.** Anything else — another algorithm (e.g. Bernstein-Vazirani, random circuit sampling) or a state preparation / benchmark (e.g. GHZ or Bell states, randomized benchmarking) — is **not** written as an algorithm. Leave the algorithm columns empty for it, and flag it in the review table ("not one of the five approved algorithms: <name>") so the user can decide. The rest of the paper's row (Data Type, hardware, qubit count) is still filled normally.

**Problem Size must be written in the PDF in the column's unit** (Rule Zero). If the paper gives only the instance itself and not its size in that unit — e.g. Shor "factoring N = 15" with no number of bits stated — leave Problem Size empty and report the instance in the review table. Converting N = 15 to 4 bits is a calculation.

**Several instances of the same algorithm** (e.g. QAOA on a 3-node and a 4-node graph): write the **largest** instance, and its own Runtime.

For an `Experimental` or `Simulation` paper that runs an algorithm at small scale, fill Algorithm and Problem Size; the "Required" columns follow §6.3, and Runtime is filled only if the paper writes it as a number in the text.

**Why these are not scored:** the four flags are defined for measured values. Resource numbers are calculations by design, so scoring them would deduct the same points from every cell and say nothing. They are written plainly with their unit.

### 6.6 Assumed hardware values (Theoretical estimate and Simulation rows)
A resource-estimate or simulation paper states the hardware it assumes (e.g. "X gate time is 25 µs"). Write an assumed value into the matching hardware column as a plain number and unit, **with no score** — but only if the paper states **that same quantity** (Rule Zero): an assumed gate time goes into the gate-time column; an assumed *error rate* does **not** go into a *fidelity* column, and a *decay rate* (s⁻¹) does **not** go into a T₁/T₂ column. Report such values in the review table instead. `Data Type = Theoretical estimate` or `Simulation` marks these values as assumptions and keeps them apart from measured values.

---

## 7. Step 4 — Reliability Score (columns of §6.2 and §6.4, Experimental rows)

**Identical to `quantum_eval_instructions.md` §6 — the same four flags with the same deductions and the same trigger rules; nothing is added or changed.** Start at 10:

| Flag | Deduction | Applies when |
|---|---|---|
| F1 — Undemonstrated scalability claim | −4 | The paper claims a specific result of this paper will hold at a larger qubit/photon count or in a different architecture, without demonstrating it. Paper-level: applies to every scored value of the paper. General statements about the field do not trigger it. |
| F2 — Raw vs. corrected | −3 | Single-Qubit Gate Fidelity, Two-Qubit Gate Fidelity and Readout Fidelity only: it is not stated whether the value is raw or corrected (e.g., SPAM-corrected), or only a corrected value is given. |
| F3 — Design vs. fitted parameter | −2 | The value was chosen/programmed rather than obtained from data. Applied by default to Single-Qubit Gate Time, Two-Qubit Gate Time, Readout Time and Transport Time. |
| F4 — Incidental vs. primary | −1 | The value appears only as background; characterizing it is not a goal of the paper. Does not trigger if the paper or its supplement dedicates a section, figure or table to it. |

Final score = 10 + F1 + F2 + F3 + F4, minimum 0.

**Cell format:** `value ± uncertainty unit (F1,F2,F3,F4,total)` and nothing else (see the dry-data rule in §6). Omit `± uncertainty` if none is given; `~` before the value if it is approximate. A protocol inferred from a labeled figure passes Gate 5; say so in the review table, not in the cell.

---

## 8. Step 5 — Review, Then Write

1. **Show the user a review table first.** For every column: the value, its score and one line per deduction saying which flag and why; every empty column with the reason (not reported / quoted from another paper / failed Gate 4 / failed Gate 5 / not applicable to this platform); any judgment call. Remind the user that Journal and URL need manual entry.
2. **Only after the user approves**, write a JSON file and run (exception: if the project's `CLAUDE.md` turns on direct-write mode, write without waiting and show the review table right after writing):
   `python3 "/Users/romimarcu/שנה ד סמסטר ב/project -Sivan - claude/Final/write_algo_to_db.py" <json_file>`

```json
{
  "skill": "quantum-algo-eval",
  "platform": "Neutral Atoms",
  "paper_title": "<full title>",
  "authors": "<full author list>",
  "institution": "<lab / university>",
  "year": 2025,
  "parameters": {
    "Data Type": "Experimental",
    "Two-Qubit Gate Fidelity": "99.5% (0,0,0,0,10)",
    "Physical Qubit Count": "60",
    "Algorithm": "QAOA",
    "Problem Size": "8 nodes",
    "Runtime": "450 µs"
  }
}
```
One JSON file (and one writer call) per row. Only include columns that have a value. If a website prompt names a `pending_review` folder, save the JSON there instead and do not call the writer.

Never modify `Superconducting Circuits.xlsx`, `Trapped Ions.xlsx`, `Neutral Atoms.xlsx` or `Photonics.xlsx`.

---

## 9. Execution Order Summary

```
0. Source admissibility (excluded types → stop)
0.5 find_in_hardware_db.py → FOUND: linked mode (skip §6.2 / §6.4, same platform and title)
1. Data Type (Experimental / Theoretical estimate / Simulation) and Platform
2. Gates 1–3 → any fail: stop
3. One row per algorithm. Fill: hardware & noise (§6.2), qubit count (§6.3), photonic (§6.4), algorithm (§6.5), assumptions (§6.6) — numbers and units only
4. Scored columns: Gate 4 → Gate 5 → flags F1–F4 → value ± unc unit (F1,F2,F3,F4,total)
5. Review table → user approval → writer script
```
