# carbon-aware-scheduling-cpsat

1. **Question:** when is an exact solver (CP-SAT) worth using instead of a simple greedy rule to move computing jobs to hours with cleaner electricity?
2. **Setup:** computer-generated jobs with deadlines, a limited number of GPUs, and real half-hourly carbon intensity data for Great Britain.
3. **Main result:** CP-SAT causes less carbon than greedy when jobs can wait and capacity is short; when jobs can hardly wait, the two are practically the same.
4. **Limits:** the main result assumes that the future carbon intensity is known exactly, and no job was run on a real cluster.
5. **Warning:** the forecast and persistence results cannot be trusted and are being rerun (see the note below).

> **⚠ Do not rely on the forecast and persistence results.** They are marked with ⚠ wherever they appear.
>
> All jobs of an instance are planned at one moment. Both kinds of results use values that did not exist yet at that moment:
>
> - **Forecast:** for past hours, the API returns the last forecast it made, not the one that existed when the jobs were planned. That last version is closer to the truth, so the savings shown are probably too high.
> - **Persistence** ("the same as 24 hours earlier"): jobs can be planned for more than a day ahead. For those hours, the value of 24 hours earlier is itself still in the future.
>
> **Being rerun:** both are run again with only the information that existed at the moment of planning, on dates for which the forecasts were archived as they were issued. The new results are not in this repository yet, and no number here was changed.
>
> **Not affected:** Experiment B and all rows marked `oracle`. They assume perfect knowledge on purpose and show the best case.

**Where CP-SAT beats greedy (Experiment B, perfect knowledge).** Darker means that CP-SAT saves more carbon compared with greedy. Hatched fields have no result, because greedy could not place every job there.

![Heatmap of the mean carbon gap of greedy over CP-SAT, by number of jobs, contention and slack](results/fig_b_gap_heatmap.png)

**Savings compared with starting every job as soon as possible (Experiment A).** Only the left column (oracle) can be used; ⚠ the forecast and persistence columns are not reliable and are being rerun.

![Carbon savings by slack for oracle, forecast and persistence; the forecast and persistence panels are marked as not reliable](results/fig_a_savings.png)

Status: research code, version 0.1.0. **Paper: in preparation, not submitted.**

## 1. Problem

When does an exact constraint-programming scheduler (CP-SAT) place
deadline-constrained compute jobs on a capacity-limited cluster with less
carbon than a greedy heuristic, given half-hourly carbon intensity of the GB
grid, and when is greedy already enough?

## 2. Why it matters

Batch compute with deadline slack can be moved in time to hours when the grid is cleaner.
Choosing the scheduler costs engineering effort and solve time, so it helps to know where an exact method pays off.
The answer depends on slack, capacity contention and how good the carbon forecast is, which this study varies directly (⚠ the forecast part is not reliable and is being rerun, see the note at the top).

## 3. Method

```
 NESO GB Carbon Intensity API --> data/raw/*.csv --> src/data.py --> CI per 30-min slot
                                                     (oracle = actual | API forecast | persistence)
                                                                     |
 src/jobs.py: seeded synthetic jobs ----------------------------+    |
   (release, duration, deadline from slack, kW, GPU demand)     |    |
   capacity from target contention                              v    v
                                                    Instance(jobs, CI, capacity)
                                         +-------------------+-------------------+
                                         v                   v                   v
                                 CP-SAT (exact)      greedy (EDF, cheapest   ASAP and other
                                 src/scheduler/      fitting window)         carbon-unaware
                                 cpsat.py            greedy.py               baselines
                                         +-------------------+-------------------+
                                                             v
                               src/metrics.py: carbon on ACTUAL CI, savings, violations
                                                             v
                       results/*.json --> results/SUMMARY.md, results/fig_*.pdf, this README
```

- **Jobs**: fixed duration, release time, hard deadline, constant power draw, integer GPU demand; 30-minute slots; workloads are synthetic (see `docs/workloads.md`).
- **CP-SAT**: one interval per job with start in `[release, deadline - duration]`, `AddCumulative` per resource plus redundant time-indexed capacity rows, objective = sum of power x slot hours x CI over occupied slots in integer milligrams; one worker, fixed seed, deterministic time limit (`src/scheduler/params.py`). No schedule means the status is `INFEASIBLE`, never a fallback.
- **Greedy**: earliest deadline first; each job takes its cheapest window that still fits every resource; a job that does not fit is reported unscheduled, never placed late.
- **ASAP** and the other counterfactuals in `src/baselines.py` (latest start, random start) ignore carbon; ASAP may run late and records it.
- Every schedule is scored on the **actual** CI, whatever CI it was planned on. Means carry percentile bootstrap 95% confidence intervals over N seeded instances. Full model and the audit of the code it was extracted from: `docs/extraction_audit.md`.

## 4. Results

All numbers below are generated from `results/*.json` by `scripts/make_summary.py`;
full tables, CP-SAT status counts and provenance are in `results/SUMMARY.md`.
Figures: `results/fig_b_gap_heatmap.pdf`, `results/fig_b_runtime.pdf`,
`results/fig_a_savings.pdf`, `results/fig_c_baselines.pdf`
(⚠ the last two contain forecast and persistence panels, which are not reliable and are being rerun).

<!-- RESULTS:BEGIN (generated by scripts/make_summary.py from results/*.json; do not edit) -->

**Experiment B: where CP-SAT beats greedy.** Window `winter` 2025-12-01T00:00Z to 2026-03-01T00:00Z (end exclusive, 90 of 90 days used), SHA-256 `519883800db8ddee268737b4c0f8e59db59b0f87c2766b8644d34c119c7e0fae`; oracle CI; N = 30 instances per cell. Mean carbon gap of greedy over CP-SAT, % [bootstrap 95% CI] (n = paired instances if below N):

| slack | contention | 4 jobs | 25 jobs | 100 jobs | 250 jobs | 500 jobs |
|---|---|---|---|---|---|---|
| loose (3) | low (0.5) | 0.47 [0.00, 1.20] | 0.09 [0.00, 0.28] | 0.72 [0.30, 1.22] | 1.24 [0.55, 2.07] | 1.50 [0.60, 2.56] |
| loose (3) | med (0.9) | 1.68 [0.23, 4.02] | 2.84 [1.74, 4.16] | 4.46 [3.36, 5.66] | 4.49 [3.57, 5.46] | 4.91 [3.75, 6.20] |
| loose (3) | high (1.3) | 6.32 [2.83, 10.38] | 4.47 [3.38, 5.75] | 6.03 [4.59, 7.78] n=29 | 5.59 [4.56, 6.74] n=29 | 6.34 [5.04, 7.81] |
| med (1) | low (0.5) | 0.00 [0.00, 0.00] | 0.00 [0.00, 0.00] | 0.00 [0.00, 0.00] | 0.00 [0.00, 0.00] | 0.00 [0.00, 0.00] |
| med (1) | med (0.9) | 0.24 [0.00, 0.73] | 0.68 [0.28, 1.14] n=28 | 1.35 [0.81, 2.06] n=29 | 1.94 [1.39, 2.49] n=22 | 1.81 [1.15, 2.46] n=20 |
| med (1) | high (1.3) | 1.63 [0.31, 3.42] n=24 | 1.71 [1.16, 2.37] n=18 | 2.10 [1.12, 3.63] n=5 | n/a n=0 | 5.41 [2.80, 7.61] n=3 |

Tight slack (0.25): largest cell mean 0.34 %. Crossover cells (CI lower bound > 0): 23 of 45. Negative gaps: 0 of 1087 paired instances. Greedy left jobs unscheduled in 135 instances where CP-SAT found a complete schedule; 128 instances have no deadline-respecting schedule (proven). CP-SAT hit its time limit in 137 of 1350 solves, at most 0.62 % above its proven bound.

**Experiment A: savings vs ASAP** (25 jobs, contention 0.9, N = 30 per cell; scheduled on the CI shown, scored on actual CI), % [bootstrap 95% CI]. ⚠ Rows marked with ⚠ are not reliable and are being rerun (why: note at the top):

| window | CI used | slack 1: CP-SAT | slack 1: greedy | slack 3: CP-SAT | slack 3: greedy |
|---|---|---|---|---|---|
| winter | oracle | 9.69 [8.05, 11.48] | 8.97 [7.46, 10.61] | 22.23 [17.94, 26.51] | 19.81 [15.51, 24.24] |
| winter | forecast (⚠ not reliable, being rerun) | 8.94 [7.29, 10.76] | 7.97 [6.42, 9.62] | 20.48 [16.41, 24.73] | 18.08 [13.84, 22.52] |
| winter | persistence (⚠ not reliable, being rerun) | 5.16 [3.05, 7.24] | 4.02 [2.00, 6.02] | 9.97 [5.79, 14.26] | 7.66 [2.16, 12.80] |
| summer | oracle | 14.46 [12.04, 17.09] | 13.38 [10.91, 16.13] | 27.56 [23.67, 31.57] | 23.81 [19.16, 28.45] |
| summer | forecast (⚠ not reliable, being rerun) | 13.52 [11.04, 16.24] | 12.26 [9.71, 15.12] | 26.39 [22.48, 30.39] | 22.70 [17.88, 27.50] |
| summer | persistence (⚠ not reliable, being rerun) | 12.76 [10.27, 15.41] | 11.28 [8.43, 14.12] | 21.95 [16.56, 27.12] | 19.08 [13.39, 24.46] |

Data: `winter` 2025-12-01T00:00Z to 2026-03-01T00:00Z (end exclusive, 90 of 90 days used), SHA-256 `519883800db8ddee268737b4c0f8e59db59b0f87c2766b8644d34c119c7e0fae`; `summer` 2026-06-01T00:00Z to 2026-08-30T00:00Z (end exclusive, 89 of 90 days used), SHA-256 `556744bb1cb4616e7be09c720e253016f2d9929037c1affbeea5ca14c4b1604a`. Negative-savings instances across all Experiment A cells: 103 (listed in results/SUMMARY.md; ⚠ all of them in the marked forecast and persistence rows).

**Experiment C: the counterfactual matters.** CP-SAT savings at slack 1 against three carbon-unaware baselines, % [bootstrap 95% CI]. ⚠ Rows marked with ⚠ are not reliable and are being rerun (why: note at the top):

| window | CI used | vs asap | vs random_start | vs latest_start |
|---|---|---|---|---|
| winter | oracle | 9.69 [8.05, 11.50] | 11.22 [9.73, 12.78] | 12.41 [9.86, 15.07] |
| winter | forecast (⚠ not reliable, being rerun) | 8.94 [7.26, 10.76] | 10.49 [9.01, 12.06] | 11.69 [9.16, 14.41] |
| winter | persistence (⚠ not reliable, being rerun) | 5.16 [3.03, 7.22] | 6.77 [4.93, 8.61] | 8.04 [5.26, 10.99] |
| summer | oracle | 14.46 [12.06, 17.10] | 13.86 [12.60, 15.13] | 12.90 [11.27, 14.54] |
| summer | forecast (⚠ not reliable, being rerun) | 13.52 [11.11, 16.18] | 12.92 [11.62, 14.24] | 11.95 [10.28, 13.61] |
| summer | persistence (⚠ not reliable, being rerun) | 12.76 [10.29, 15.54] | 12.15 [10.94, 13.41] | 11.16 [9.52, 12.77] |

<!-- RESULTS:END -->

## 5. Reproduce

Requires Python >= 3.11 and [uv](https://docs.astral.sh/uv/). The GB data is
downloaded by the first step (about 15 requests, one per second); the
experiments then take roughly an hour on 14 cores, almost all of it
Experiment B.

bash:

```bash
uv sync --locked
bash reproduce.sh
uv run --locked pytest -q
uv run --locked ruff check .
bash scripts/banned_terms.sh
```

PowerShell:

```powershell
uv sync --locked
pwsh -File reproduce.ps1
uv run --locked pytest -q
uv run --locked ruff check .
pwsh -File scripts/banned_terms.ps1
```

`reproduce.sh` runs: fetch (only missing windows) -> Experiment B -> A -> C ->
figures -> `results/SUMMARY.md` and the results block above. Results do not
depend on the number of worker processes; only wall-clock times do. The API
can revise historical values, so a fresh download may differ from the files
used here: compare its SHA-256 with `DATASETS.md`.

## 6. Limitations

- **Average, not marginal, intensity.** The API reports the average intensity of the GB generation mix. Shifting load changes which plant runs at the margin, which this study does not model.
- **Synthetic workloads.** Durations, releases, power and GPU demand are drawn from round-number distributions (`docs/workloads.md`), not from a real trace.
- **Fixed-duration, non-preemptive, independent jobs** with constant power; no precedence, no pausing, no speed scaling.
- **Single region (GB)** and **one 90-day window per season** (winter 2025-26, summer 2026). One summer day was dropped because its actual intensity was recorded as 0.
- **No live execution.** Jobs are never run; carbon is computed from the data.
- **Oracle mode is an upper bound.** Experiment B and the oracle rows of A and C schedule with perfect knowledge of the actual CI.
- **The baseline is a modelling assumption.** Savings depend on which carbon-unaware counterfactual is assumed (Experiment C); there is no single "true" baseline.
- **⚠ Forecast and persistence results are not reliable and are being rerun** (why: note at the top). They use the forecast exactly as returned by the API and a 24-hour persistence forecast; no other forecaster was tried.
- **Null and weak findings.** With tight slack, or when capacity does not bind, CP-SAT and greedy give the same or practically the same carbon (Experiment B). Persistence forecasts in winter give the weakest savings, with confidence intervals that reach zero at the largest slack and individual instances that emit more than ASAP (Experiment A; ⚠ not reliable, being rerun). Two Experiment B cells clear the crossover rule with gaps far below any practical significance.
- **Time-limited solves.** At 100 jobs and more under high contention, many CP-SAT solves stop at the deterministic time limit with a feasible, not proven optimal, schedule; the reported gap to greedy is then a slight underestimate.
- **Selection in some cells.** Where greedy fails to place every job, those instances have no gap value; the gap in those cells uses the remaining instances only and is shown with its smaller n.
- **Runtime** is single-thread CP-SAT only; wall times were measured with 14 solves running at once and depend on the machine.

## 7. Related work

All entries below still need to be checked against the publisher's page. [VERIFY]

1. P. Wiesner, I. Behnke, D. Scheinert, K. Gontarska, L. Thamsen. "Let's Wait Awhile: How Temporal Workload Shifting Can Reduce Carbon Emissions in the Cloud." ACM/IFIP Middleware 2021. Temporal shifting of delay-tolerant jobs using grid-intensity forecasts. [VERIFY]
2. T. Sukprasert, A. Souza, N. Bashir, D. Irwin, P. Shenoy. "On the Limitations of Carbon-Aware Temporal and Spatial Workload Shifting in the Cloud." EuroSys 2024. Bounds on what shifting can achieve. [VERIFY]
3. T. Sukprasert, A. Souza, N. Bashir, D. Irwin, P. Shenoy. "On the Implications of Choosing Average versus Marginal Carbon Intensity Signals on Carbon-aware Optimizations." ACM e-Energy 2024. Why the average-vs-marginal limitation above matters. [VERIFY]
4. W. A. Hanafy, Q. Liang, N. Bashir, D. Irwin, P. Shenoy. "CarbonScaler: Leveraging Cloud Workload Elasticity for Optimizing Carbon-Efficiency." Proc. ACM on Measurement and Analysis of Computing Systems (SIGMETRICS), 2023. Elastic scaling instead of fixed-size jobs. [VERIFY]
5. A. Radovanovic et al. "Carbon-Aware Computing for Datacenters." IEEE Transactions on Power Systems, 2023. Production-scale temporal shifting with capacity curves. [VERIFY]
6. R. Bostandoost et al. Work on selecting among carbon-aware scheduling algorithms, ACM SIGEnergy Energy Informatics Review. Title, author list and year to be confirmed; closest in spirit to this study's question. [VERIFY]
7. L. Perron, F. Didier. CP-SAT solver, Google OR-Tools (version 9.15 used here). [VERIFY]
8. A. Bruce, L. Ruff, J. Kelloway, F. MacMillan, A. Rogers. "Carbon Intensity Forecast Methodology." National Grid ESO (now NESO). Source of the forecast and actual series used here. [VERIFY]

## 8. Citation

If you use this code, cite it via `CITATION.cff` (GitHub shows a "Cite this
repository" button), or:

```bibtex
@software{nalawade_carbon_aware_scheduling_cpsat,
  author  = {Nalawade, Tanishq},
  title   = {carbon-aware-scheduling-cpsat: CP-SAT vs greedy carbon-aware scheduling on GB grid data},
  version = {0.1.0},
  year    = {2026},
  note    = {Paper in preparation, not submitted}
}
```

## Repository layout

| Path | Contents |
|---|---|
| `src/` | model, schedulers (`scheduler/cpsat.py`, `greedy.py`, `asap.py`, `params.py`), baselines, metrics, generator, seeds, data loader; standard library + OR-Tools only |
| `experiments/` | `exp_crossover.py` (B), `exp_slack.py` (A), `exp_baseline.py` (C), `config.yaml`, plots |
| `scripts/` | `fetch_gb.py`, `make_summary.py`, `banned_terms.sh` / `.ps1` |
| `tests/` | pytest suite (deadline, capacity, CP-SAT <= greedy, determinism, baselines, metrics, data loader) |
| `results/` | JSON results, figures, `SUMMARY.md` |
| `data/sample/` | 7-day sample of the GB data used by the tests |
| `docs/` | `extraction_audit.md`, `workloads.md` |

## Licence and data

Code: Apache-2.0 (`LICENSE`). Data: NESO GB Carbon Intensity API, CC BY 4.0;
attribution in `NOTICE` and details in `DATASETS.md`. No other data source is used.
