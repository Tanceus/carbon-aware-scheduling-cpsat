# carbon-aware-scheduling-cpsat

1. **Question:** when is an exact solver (CP-SAT) worth using instead of a simple rule to move computing jobs to hours with cleaner electricity?
2. **Setup:** computer-generated jobs and jobs from a real GPU cluster trace, with assumed deadlines, a limited number of GPUs and real half-hourly carbon intensity data for Great Britain.
3. **Everything known in advance:** CP-SAT causes less carbon than greedy when jobs can wait and capacity is short, but simple heuristics come close. With loose slack, the best of three closes most of that gap; with medium slack it closes less than half of it in some cells.
4. **Jobs arriving over time, only forecasts known:** CP-SAT saves carbon compared with starting jobs immediately, but shows no significant gain over the best simple heuristic after correction for multiple tests (trace jobs only).
5. **Limits:** one power grid (Great Britain), simulation only, no job was run on a real cluster.

> **⚠ Rows, columns and chart panels marked with ⚠ (`forecast` and `persistence`) are not achievable savings.** They use values that did not all exist when the jobs were planned: `forecast` is the last version of each forecast, and `persistence` uses, for slots more than 24 hours ahead, measurements from after the decision. They are kept for comparison.
>
> The realistic versions are `issued` (instead of `forecast`) and `last_day` (instead of `persistence`). They use only information that existed at the decision, on other dates (summer 2023 and winter 2023-24), so they correct the size of the effect, not the single rows. Experiment A is in section 4, Experiment C in `results/SUMMARY.md`. The `oracle` rows know the future as well: they are an upper bound, not achievable savings.

**Where CP-SAT beats greedy (Experiment B, winter, computer-generated jobs, everything known in advance).** Darker means that CP-SAT saves more carbon compared with greedy; n is the number of cases behind a value. Hatched fields have no result, because greedy never placed every job there. In the hatched fields with tight slack, nearly all cases have no valid schedule at all ("proven infeasible"), so no method could place every job.

![Heatmap of the mean carbon gap of greedy over CP-SAT, by number of jobs, contention and slack](results/fig_b_gap_heatmap.png)

**What is left of the advantage (high contention, loose slack, at least 100 jobs).** Left: CP-SAT's carbon gap to greedy. Middle: its gap to the best simple heuristic. In both, everything is known in advance. Right: its gap to the best simple heuristic when jobs arrive over time and only issued forecasts are known. The right panel uses trace jobs only and carbon data from other dates, so the step to it is not a controlled comparison.

![CP-SAT's carbon gap to greedy, to the best heuristic, and in the online experiment](results/fig_edge.png)

Status: research code, version 0.4.0. **Paper: in preparation, not submitted.**

**New in 0.4.0** (each experiment was specified in `docs/preregistration.md` before it was run; results in section 4):

- Experiments A and B repeated with jobs from a real GPU cluster trace.
- Two stronger heuristics, best-of-k and a local search, next to greedy.
- Experiment F: online scheduling. Jobs arrive over time and only the forecasts issued by then are known.
- Experiments A and C repeated with forecasts as they had been issued. The forecast rows of earlier versions used values published too late to plan with.
- Experiment G: solve time and gap for up to 1000 jobs.
- An estimate of the solver's own carbon, and crossover counts corrected for multiple tests (both for results that were already known when the analysis was specified).

## 1. Problem

When does an exact constraint-programming scheduler (CP-SAT) place
deadline-constrained compute jobs on a capacity-limited cluster with less
carbon than a greedy heuristic, given half-hourly carbon intensity of the GB
grid, and when is a simple heuristic already enough? Does the answer change when
jobs arrive over time and only a forecast is known?

## 2. Why it matters

Batch compute with deadline slack can be moved in time to hours when the grid is cleaner.
Choosing the scheduler costs engineering effort and solve time, so it helps to know where an exact method pays off.
The answer depends on slack, capacity contention and how good the carbon forecast is, which this study varies directly.

## 3. Method

```
 NESO GB Carbon Intensity API --> data/raw/*.csv --> src/data.py --> CI per 30-min slot
                                                     (oracle = actual | forecast | persistence)
                                                                     |
 src/jobs.py: seeded synthetic jobs, or trace jobs -------------+    |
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

- **Jobs**: fixed duration, release time, hard deadline, constant power draw, integer resource demand; 30-minute slots. Synthetic jobs come from a seeded generator, trace jobs from the Alibaba GPU cluster trace 2020 (both in `docs/workloads.md`).
- **CP-SAT**: one interval per job with start in `[release, deadline - duration]`, `AddCumulative` per resource plus redundant time-indexed capacity rows, objective = sum of power x slot hours x CI over occupied slots in integer milligrams; one worker, fixed seed, deterministic time limit (`src/scheduler/params.py`). Offline, a solve without a schedule is reported with its status and never replaced by a fallback; online, greedy's plan is used for that slot and the case is counted.
- **Greedy**: earliest deadline first; each job takes its cheapest window that still fits every resource; a job that does not fit is reported unscheduled, never placed late (online, the simulator runs it in the earliest free slots and counts it as late, for every policy).
- **Stronger heuristics** (`src/scheduler/heuristics.py`): *best-of-k*, the best of greedy in 32 random job orders and its own; *local search*, which re-places single jobs and pairs starting from greedy's schedule. The *best heuristic* is the best of all three per instance.
- **Online** (`src/online.py`): in every slot with waiting jobs the policy plans all of them again with the newest forecast issued by then. It is never given a later job, a later forecast or an actual intensity (`tests/test_online.py`).
- **ASAP** and the other counterfactuals in `src/baselines.py` (latest start, random start) ignore carbon; ASAP may run late and records it.
- **Wiesner-style shifting** (`src/scheduler/wiesner.py`), re-implemented from the paper text of Wiesner et al. (Middleware 2021, section 5.2.1; their code was not consulted): every job is shifted on its own to its cheapest contiguous window (non-interrupting) or to its cheapest individual slots (interrupting). As in the paper, capacity is ignored, so these schedules are compared on carbon and on how often they exceed capacity, not offered as feasible alternatives.
- **Experiments.** B: CP-SAT vs greedy over job count x contention x slack (winter, and the same jobs on the summer window). A: savings vs slack under three CI information modes, repeated on two 2023 windows with forecasts as they had been issued at the decision. C: savings against three counterfactuals. D: scale with a training / batch / ETL job mix and two capacity-limited resources (GPU count and power). E: a stylized greener-grid sensitivity that shrinks the CI's variation around its mean. F: online, trace jobs, issued forecasts. G: scaling to 1000 jobs.
- Every schedule is scored on the **actual** CI, whatever CI it was planned on. Means carry percentile bootstrap 95% confidence intervals over N seeded instances. Full model and the audit of the code it was extracted from: `docs/extraction_audit.md`.

## 4. Results

All numbers below are generated from `results/*.json` by `scripts/make_summary.py`;
full tables, CP-SAT status counts and provenance are in `results/SUMMARY.md`.
Figures: `results/fig_b_gap_heatmap.pdf`, `results/fig_b_runtime.pdf`,
`results/fig_b_summer_gap_heatmap.pdf`, `results/fig_b_summer_runtime.pdf`,
`results/fig_a_savings.pdf`, `results/fig_c_baselines.pdf`,
`results/fig_d_gap_heatmap.pdf`, `results/fig_d_runtime.pdf`,
`results/fig_e_sensitivity.pdf`, `results/fig_payoff.pdf`,
`results/fig_trace_workload.pdf`, `results/fig_b_trace_gap_heatmap.pdf`,
`results/fig_b_trace_summer_gap_heatmap.pdf`, `results/fig_scaling.pdf` and
`results/fig_edge.pdf` (CP-SAT's gap to greedy, to the best heuristic, and online).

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

Tight slack (0.25): largest cell mean 0.34 %. Crossover cells (CI lower bound > 0) by minimum paired instances: n >= 2: 23 of 45; n >= 10: 21 of 45. Negative gaps: 0 of 1087 paired instances. Greedy left jobs unscheduled in 135 instances where CP-SAT found a complete schedule; 128 instances have no deadline-respecting schedule (proven). CP-SAT hit its time limit in 137 of 1350 solves; relative gap between incumbent and proven bound, (incumbent - bound) / incumbent, at most 0.62 %.

Crossover cells, with the status of the CP-SAT solves behind each gap. Gaps use CP-SAT's best schedule found. Where CP-SAT hit its time limit (FEASIBLE), the reported gap is a lower bound.

| jobs | contention | slack | gap % mean [95% CI] | paired | OPTIMAL | FEASIBLE | crossover n >= 2 | crossover n >= 10 |
|---|---|---|---|---|---|---|---|---|
| 4 | med (0.9) | loose (3) | 1.68 [0.23, 4.02] | 30 | 30 | 0 | yes | yes |
| 4 | high (1.3) | med (1) | 1.63 [0.31, 3.42] | 24 | 24 | 0 | yes | yes |
| 4 | high (1.3) | loose (3) | 6.32 [2.83, 10.38] | 30 | 30 | 0 | yes | yes |
| 25 | med (0.9) | med (1) | 0.68 [0.28, 1.14] | 28 | 28 | 0 | yes | yes |
| 25 | med (0.9) | loose (3) | 2.84 [1.74, 4.16] | 30 | 30 | 0 | yes | yes |
| 25 | high (1.3) | med (1) | 1.71 [1.16, 2.37] | 18 | 18 | 0 | yes | yes |
| 25 | high (1.3) | loose (3) | 4.47 [3.38, 5.75] | 30 | 30 | 0 | yes | yes |
| 100 | low (0.5) | loose (3) | 0.72 [0.30, 1.22] | 30 | 30 | 0 | yes | yes |
| 100 | med (0.9) | med (1) | 1.35 [0.81, 2.06] | 29 | 29 | 0 | yes | yes |
| 100 | med (0.9) | loose (3) | 4.46 [3.36, 5.66] | 30 | 30 | 0 | yes | yes |
| 100 | high (1.3) | med (1) | 2.10 [1.12, 3.63] | 5 | 5 | 0 | yes | no |
| 100 | high (1.3) | loose (3) | 6.03 [4.59, 7.78] | 29 | 19 | 10 | yes | yes |
| 250 | low (0.5) | loose (3) | 1.24 [0.55, 2.07] | 30 | 30 | 0 | yes | yes |
| 250 | med (0.9) | tight (0.25) | 0.02 [0.00, 0.04] | 29 | 29 | 0 | yes | yes |
| 250 | med (0.9) | med (1) | 1.94 [1.39, 2.49] | 22 | 22 | 0 | yes | yes |
| 250 | med (0.9) | loose (3) | 4.49 [3.57, 5.46] | 30 | 25 | 5 | yes | yes |
| 250 | high (1.3) | loose (3) | 5.59 [4.56, 6.74] | 29 | 6 | 23 | yes | yes |
| 500 | low (0.5) | loose (3) | 1.50 [0.60, 2.56] | 30 | 30 | 0 | yes | yes |
| 500 | med (0.9) | tight (0.25) | 0.01 [0.00, 0.02] | 27 | 27 | 0 | yes | yes |
| 500 | med (0.9) | med (1) | 1.81 [1.15, 2.46] | 20 | 19 | 1 | yes | yes |
| 500 | med (0.9) | loose (3) | 4.91 [3.75, 6.20] | 30 | 17 | 13 | yes | yes |
| 500 | high (1.3) | med (1) | 5.41 [2.80, 7.61] | 3 | 2 | 1 | yes | no |
| 500 | high (1.3) | loose (3) | 6.34 [5.04, 7.81] | 30 | 3 | 27 | yes | yes |

Greedy failed, CP-SAT complete: % of the N instances per cell where CP-SAT placed every job and greedy left at least one unscheduled (count/N):

| slack | contention | 4 jobs | 25 jobs | 100 jobs | 250 jobs | 500 jobs |
|---|---|---|---|---|---|---|
| tight (0.25) | low (0.5) | 0.00 (0/30) | 0.00 (0/30) | 0.00 (0/30) | 0.00 (0/30) | 0.00 (0/30) |
| tight (0.25) | med (0.9) | 0.00 (0/30) | 0.00 (0/30) | 0.00 (0/30) | 3.33 (1/30) | 10.00 (3/30) |
| tight (0.25) | high (1.3) | 0.00 (0/30) | 13.33 (4/30) | 6.67 (2/30) | 3.33 (1/30) | 3.33 (1/30) |
| med (1) | low (0.5) | 0.00 (0/30) | 0.00 (0/30) | 0.00 (0/30) | 0.00 (0/30) | 0.00 (0/30) |
| med (1) | med (0.9) | 0.00 (0/30) | 6.67 (2/30) | 3.33 (1/30) | 26.67 (8/30) | 33.33 (10/30) |
| med (1) | high (1.3) | 20.00 (6/30) | 40.00 (12/30) | 83.33 (25/30) | 100.00 (30/30) | 90.00 (27/30) |
| loose (3) | low (0.5) | 0.00 (0/30) | 0.00 (0/30) | 0.00 (0/30) | 0.00 (0/30) | 0.00 (0/30) |
| loose (3) | med (0.9) | 0.00 (0/30) | 0.00 (0/30) | 0.00 (0/30) | 0.00 (0/30) | 0.00 (0/30) |
| loose (3) | high (1.3) | 0.00 (0/30) | 0.00 (0/30) | 3.33 (1/30) | 3.33 (1/30) | 0.00 (0/30) |

**Experiment B on the summer window (same jobs).** Window `summer` 2026-06-01T00:00Z to 2026-08-30T00:00Z (end exclusive, 89 of 90 days used), SHA-256 `556744bb1cb4616e7be09c720e253016f2d9929037c1affbeea5ca14c4b1604a`; same layout as above:

| slack | contention | 4 jobs | 25 jobs | 100 jobs | 250 jobs | 500 jobs |
|---|---|---|---|---|---|---|
| loose (3) | low (0.5) | 0.00 [0.00, 0.00] | 0.00 [0.00, 0.00] | 0.59 [0.20, 1.04] | 3.54 [2.28, 4.87] | 2.71 [1.86, 3.71] |
| loose (3) | med (0.9) | 1.17 [0.16, 2.56] | 3.94 [2.55, 5.65] | 6.01 [4.69, 7.48] | 5.96 [5.13, 6.81] | 6.14 [5.17, 7.17] |
| loose (3) | high (1.3) | 5.97 [2.99, 9.47] | 7.26 [5.70, 8.91] | 7.68 [6.32, 9.17] | 6.74 [5.88, 7.60] | 6.87 [5.72, 8.21] |
| med (1) | low (0.5) | 0.00 [0.00, 0.00] | 0.00 [0.00, 0.00] | 0.00 [0.00, 0.00] | 0.00 [0.00, 0.00] | 0.00 [0.00, 0.00] |
| med (1) | med (0.9) | 0.59 [0.00, 1.68] n=28 | 1.60 [0.66, 2.84] n=29 | 2.27 [1.40, 3.28] n=28 | 2.40 [1.75, 3.11] n=23 | 2.19 [1.23, 3.24] n=18 |
| med (1) | high (1.3) | 2.80 [0.65, 5.79] n=23 | 4.47 [2.41, 6.88] n=19 | 3.15 [1.42, 5.16] n=7 | 3.24 (n<2) n=1 | 2.06 (n<2) n=1 |

summer: Crossover cells (CI lower bound > 0) by minimum paired instances: n >= 2: 22 of 45; n >= 10: 21 of 45. Negative gaps: 0 of 1088 paired instances. Greedy left jobs unscheduled in 134 instances where CP-SAT found a complete schedule. CP-SAT hit its time limit in 144 of 1350 solves.

**Experiment B: longer time limit.** In 500-job cells where more than 50 % of CP-SAT solves stopped at the deterministic limit (30), the first 10 instances were solved again with a limit of 300; gap on the instances paired at both limits, % [bootstrap 95% CI]:

| window | cell | status at longer limit | paired | gap, standard limit | gap, longer limit | change, pp |
|---|---|---|---|---|---|---|
| winter | 500 jobs, high, loose | FEASIBLE 5, OPTIMAL 5 | 10 | 5.26 [3.46, 7.69] | 5.27 [3.49, 7.72] | 0.01 [0.01, 0.02] |
| winter | 500 jobs, high, med | FEASIBLE 6, OPTIMAL 4 | 1 | 2.80 (n<2) | 2.80 (n<2) | 0.00 (n<2) |
| summer | 500 jobs, high, loose | FEASIBLE 5, OPTIMAL 5 | 10 | 7.51 [4.93, 10.65] | 7.53 [4.94, 10.66] | 0.02 [0.01, 0.03] |
| summer | 500 jobs, high, med | FEASIBLE 3, OPTIMAL 7 | 0 | n/a | n/a | n/a |

**Experiment B: Wiesner-style baseline** (re-implemented from the paper; each job shifted on its own, capacity ignored as in the paper). Instances whose schedule exceeds capacity in some slot, and mean carbon vs CP-SAT, % (negative = less carbon than CP-SAT, reached only by exceeding capacity or splitting jobs), over all cells of each contention level:

| window | contention | non-interrupting: over capacity | non-interrupting: carbon vs CP-SAT, % | interrupting: over capacity | interrupting: carbon vs CP-SAT, % |
|---|---|---|---|---|---|
| winter | low (0.5) | 48 of 450 (10.67 %) | -0.07 | 67 of 450 (14.89 %) | -1.32 |
| winter | med (0.9) | 232 of 450 (51.56 %) | -1.09 | 279 of 450 (62.00 %) | -2.32 |
| winter | high (1.3) | 419 of 450 (93.11 %) | -4.98 | 424 of 450 (94.22 %) | -6.41 |
| summer | low (0.5) | 54 of 450 (12.00 %) | -0.13 | 66 of 450 (14.67 %) | -1.55 |
| summer | med (0.9) | 238 of 450 (52.89 %) | -1.87 | 275 of 450 (61.11 %) | -3.26 |
| summer | high (1.3) | 412 of 450 (91.56 %) | -6.86 | 420 of 450 (93.33 %) | -8.46 |

**Experiment A: savings vs ASAP** (25 jobs, contention 0.9, N = 30 per cell; scheduled on the CI shown, scored on actual CI), % [bootstrap 95% CI]:

| window | CI used | slack 1: CP-SAT | slack 1: greedy | slack 3: CP-SAT | slack 3: greedy |
|---|---|---|---|---|---|
| winter | oracle | 9.69 [8.05, 11.48] | 8.97 [7.46, 10.61] | 22.23 [17.94, 26.51] | 19.81 [15.51, 24.24] |
| winter | forecast ⚠ | 8.94 [7.29, 10.76] | 7.97 [6.42, 9.62] | 20.48 [16.41, 24.73] | 18.08 [13.84, 22.52] |
| winter | persistence ⚠ | 5.16 [3.05, 7.24] | 4.02 [2.00, 6.02] | 9.97 [5.79, 14.26] | 7.66 [2.16, 12.80] |
| summer | oracle | 14.46 [12.04, 17.09] | 13.38 [10.91, 16.13] | 27.56 [23.67, 31.57] | 23.81 [19.16, 28.45] |
| summer | forecast ⚠ | 13.52 [11.04, 16.24] | 12.26 [9.71, 15.12] | 26.39 [22.48, 30.39] | 22.70 [17.88, 27.50] |
| summer | persistence ⚠ | 12.76 [10.27, 15.41] | 11.28 [8.43, 14.12] | 21.95 [16.56, 27.12] | 19.08 [13.39, 24.46] |

⚠ `forecast` and `persistence` use information from after the decision (`persistence` only for slots more than 24 hours ahead), so they are not achievable savings; the realistic versions are the modes `issued` and `last_day`, further below.

Data: `winter` 2025-12-01T00:00Z to 2026-03-01T00:00Z (end exclusive, 90 of 90 days used), SHA-256 `519883800db8ddee268737b4c0f8e59db59b0f87c2766b8644d34c119c7e0fae`; `summer` 2026-06-01T00:00Z to 2026-08-30T00:00Z (end exclusive, 89 of 90 days used), SHA-256 `556744bb1cb4616e7be09c720e253016f2d9929037c1affbeea5ca14c4b1604a`. Negative-savings instances across the CP-SAT and greedy cells of Experiment A: 103 (listed in results/SUMMARY.md). ASAP met every deadline in all 420 Experiment A instances, so the savings are measured against a valid schedule and no deadline-respecting ASAP variant is needed.

Wiesner-style strategies on the same instances (capacity ignored, as in their paper), savings vs ASAP, % [bootstrap 95% CI]:

| window | CI used | slack 1: wiesner_ni | slack 1: wiesner_int | slack 3: wiesner_ni | slack 3: wiesner_int |
|---|---|---|---|---|---|
| winter | oracle | 9.83 [8.15, 11.59] | 11.06 [9.27, 12.91] | 23.12 [18.84, 27.51] | 24.27 [20.01, 28.60] |
| winter | forecast ⚠ | 9.00 [7.31, 10.84] | 9.69 [7.97, 11.53] | 21.36 [17.10, 25.75] | 22.02 [17.95, 26.34] |
| winter | persistence ⚠ | 5.31 [3.20, 7.34] | 6.10 [3.96, 8.13] | 11.00 [6.08, 16.00] | 11.24 [6.74, 16.05] |
| summer | oracle | 14.92 [12.42, 17.52] | 16.13 [13.75, 18.71] | 29.26 [25.31, 33.31] | 30.38 [26.46, 34.34] |
| summer | forecast ⚠ | 13.96 [11.47, 16.71] | 14.44 [12.07, 17.00] | 28.10 [24.21, 32.10] | 28.38 [24.56, 32.33] |
| summer | persistence ⚠ | 13.15 [10.59, 15.90] | 13.67 [11.21, 16.37] | 23.88 [18.26, 29.19] | 24.69 [19.43, 29.66] |

Schedules over capacity in some slot, all Experiment A cells: wiesner_ni 569 of 1260; wiesner_int 683 of 1260.

**Experiment A with forecasts that existed at the decision.** The forecast rows above use the API's last version of each forecast. Here the same experiment runs on two periods for which an archive kept the forecasts by issue time. CP-SAT savings vs ASAP at slack 5, % [bootstrap 95% CI]:

| jobs | window | oracle: actual intensity (upper bound) | forecast ⚠: stored forecast (published too late) | issued: forecast issued before the decision | persistence ⚠: value 24 h before each slot (partly after the decision) | last_day: last day measured before the decision |
|---|---|---|---|---|---|---|
| synthetic | summer_2023 | 19.88 [16.46, 23.43] | 18.83 [15.30, 22.44] | 12.27 [8.45, 16.26] | 4.24 [-3.67, 11.48] | 5.84 [-0.46, 11.61] |
| synthetic | winter_2023 | 25.14 [19.64, 30.97] | 23.56 [18.12, 29.18] | 17.96 [12.37, 24.05] | 1.95 [-13.60, 14.72] | 0.14 [-14.44, 12.47] |
| trace | summer_2023 | 21.94 [17.14, 26.82] | 20.78 [15.82, 25.81] | 11.09 [5.14, 17.18] | 2.17 [-5.61, 9.26] | 6.60 [-0.34, 12.93] |
| trace | winter_2023 | 28.22 [22.79, 33.77] | 26.63 [21.09, 32.17] | 16.83 [11.85, 21.74] | 9.70 [2.28, 16.94] | 10.35 [1.21, 18.45] |

Stored minus issued forecast on the same instances, percentage points: synthetic summer_2023 6.56 [4.23, 9.20]; synthetic winter_2023 5.60 [4.15, 7.23]; trace summer_2023 9.69 [5.80, 14.12]; trace winter_2023 9.79 [6.66, 13.25]. By the pre-registered rule the forecast rows of Experiments A and C are optimistic. All slack values and Experiment C: `results/SUMMARY.md`.

Greedy with the issued forecast at slack 5 saves, %: synthetic summer_2023 10.74 [6.40, 15.15] (worse than ASAP: greedy 4, CP-SAT 2 of 30 instances); synthetic winter_2023 16.04 [9.87, 22.18] (worse than ASAP: greedy 8, CP-SAT 5 of 30 instances); trace summer_2023 12.65 [7.19, 18.33] (worse than ASAP: greedy 9, CP-SAT 9 of 30 instances); trace winter_2023 16.71 [11.50, 22.10] (worse than ASAP: greedy 3, CP-SAT 4 of 30 instances).

**Experiment C: the counterfactual matters.** CP-SAT savings at slack 1 against three carbon-unaware baselines, % [bootstrap 95% CI]:

| window | CI used | vs asap | vs random_start | vs latest_start |
|---|---|---|---|---|
| winter | oracle | 9.69 [8.05, 11.50] | 11.22 [9.73, 12.78] | 12.41 [9.86, 15.07] |
| winter | forecast ⚠ | 8.94 [7.26, 10.76] | 10.49 [9.01, 12.06] | 11.69 [9.16, 14.41] |
| winter | persistence ⚠ | 5.16 [3.03, 7.22] | 6.77 [4.93, 8.61] | 8.04 [5.26, 10.99] |
| summer | oracle | 14.46 [12.06, 17.10] | 13.86 [12.60, 15.13] | 12.90 [11.27, 14.54] |
| summer | forecast ⚠ | 13.52 [11.11, 16.18] | 12.92 [11.62, 14.24] | 11.95 [10.28, 13.61] |
| summer | persistence ⚠ | 12.76 [10.29, 15.54] | 12.15 [10.94, 13.41] | 11.16 [9.52, 12.77] |

⚠ `forecast` and `persistence` use information from after the decision (`persistence` only for slots more than 24 hours ahead), so they are not achievable savings; the realistic versions are the modes `issued` and `last_day` (above; for Experiment C in `results/SUMMARY.md`).

ASAP met every deadline in all 60 Experiment C instances, so the savings are measured against a valid schedule and no deadline-respecting ASAP variant is needed.

**Experiment D: scale with a job mix and two resources (GPU count + power).** Window `winter` 2025-12-01T00:00Z to 2026-03-01T00:00Z (end exclusive, 90 of 90 days used), SHA-256 `519883800db8ddee268737b4c0f8e59db59b0f87c2766b8644d34c119c7e0fae`; oracle CI; N = 30 instances per cell. Job mix (assumed, docs/workloads.md): training (share 0.2, 8-32 slots, GPUs 4/8, host 0.3-0.6 kW + 0.3-0.4 kW per GPU); batch (share 0.5, 2-8 slots, GPUs 1/2, host 0.1-0.3 kW + 0.2-0.35 kW per GPU); etl (share 0.3, 1-4 slots, GPUs 0, host 0.1-0.3 kW + 0-0 kW per GPU). Resources: `gpu` (count) and `power_w` (watts); contention sets the capacity of each.

Mean carbon gap of greedy over CP-SAT, % [bootstrap 95% CI] (n = paired instances if below N):

| slack | contention | 25 jobs | 100 jobs | 250 jobs | 500 jobs |
|---|---|---|---|---|---|
| loose (3) | med (0.9) | 3.74 [2.01, 5.83] | 2.33 [1.25, 3.55] | 0.42 [-0.07, 0.90] | 1.49 [0.29, 2.81] |
| loose (3) | high (1.3) | 5.11 [3.10, 7.61] | 4.54 [2.37, 6.98] | 2.98 [1.48, 4.82] | 2.79 [1.78, 3.78] |
| med (1) | med (0.9) | 1.84 [0.74, 3.13] | 1.14 [0.44, 1.98] n=28 | 1.92 [0.73, 3.42] n=28 | 1.01 [0.49, 1.62] n=25 |
| med (1) | high (1.3) | 6.04 [2.98, 9.72] n=19 | 4.52 [2.14, 7.44] n=18 | 3.31 [1.13, 5.61] n=6 | 4.69 [2.23, 7.47] n=5 |

Crossover cells (CI lower bound > 0) by minimum paired instances: n >= 2: 15 of 16; n >= 10: 13 of 16. Negative gaps: 16 of 399 paired instances. Greedy left jobs unscheduled in 81 instances where CP-SAT found a complete schedule. CP-SAT status by job count: 25 jobs: OPTIMAL 120; 100 jobs: FEASIBLE 43, OPTIMAL 77; 250 jobs: FEASIBLE 73, OPTIMAL 47; 500 jobs: FEASIBLE 92, OPTIMAL 28. Gaps use CP-SAT's best schedule found. Where CP-SAT hit its time limit (FEASIBLE), the reported gap is a lower bound.

**Experiment D: longer time limit.** In 500-job cells where more than 50 % of CP-SAT solves stopped at the deterministic limit (30), the first 10 instances were solved again with a limit of 300; gap on the instances paired at both limits, % [bootstrap 95% CI]:

| window | cell | status at longer limit | paired | gap, standard limit | gap, longer limit | change, pp |
|---|---|---|---|---|---|---|
| winter | 500 jobs, high, loose | FEASIBLE 10 | 10 | 2.67 [1.40, 4.07] | 3.13 [1.85, 4.63] | 0.46 [0.25, 0.69] |
| winter | 500 jobs, high, med | FEASIBLE 10 | 1 | 9.60 (n<2) | 9.95 (n<2) | 0.35 (n<2) |
| winter | 500 jobs, med, loose | FEASIBLE 3, OPTIMAL 7 | 10 | 2.16 [0.55, 4.55] | 2.35 [0.58, 5.05] | 0.19 [0.02, 0.49] |
| winter | 500 jobs, med, med | FEASIBLE 5, OPTIMAL 5 | 7 | 0.57 [0.22, 0.95] | 0.59 [0.23, 1.00] | 0.02 [0.00, 0.05] |

**Experiment D: Wiesner-style baseline** (re-implemented from the paper; each job shifted on its own, capacity ignored as in the paper). Instances whose schedule exceeds capacity in some slot, and mean carbon vs CP-SAT, % (negative = less carbon than CP-SAT, reached only by exceeding capacity or splitting jobs), over all cells of each contention level:

| window | contention | non-interrupting: over capacity | non-interrupting: carbon vs CP-SAT, % | interrupting: over capacity | interrupting: carbon vs CP-SAT, % |
|---|---|---|---|---|---|
| winter | med (0.9) | 152 of 240 (63.33 %) | -1.54 | 205 of 240 (85.42 %) | -6.18 |
| winter | high (1.3) | 223 of 240 (92.92 %) | -5.25 | 236 of 240 (98.33 %) | -9.73 |

**Experiment D, warm start: CP-SAT hinted with greedy's schedule.** Same instances, seeds and limits as above; wherever greedy placed every job, CP-SAT gets greedy's schedule as a complete hint, so a returned incumbent is never above greedy's objective. Cold (above) next to warm:

Negative gaps (CP-SAT emitted more than greedy): cold 16 of 399 paired instances (from -6.564806 to -0.057943 %); warm 0 of 399 paired instances.
FEASIBLE (time-limited) solves: cold 208 of 480, warm 202 of 480. Largest relative gap between a FEASIBLE incumbent and its proven bound, (incumbent - bound) / incumbent: cold 28.74 %, warm 26.04 %.
Crossover cells (CI lower bound > 0): cold n >= 2: 15 of 16; n >= 10: 13 of 16; warm n >= 2: 16 of 16; n >= 10: 14 of 16.
Warm start: 399 solves were hinted with greedy's complete schedule and 399 of them returned a schedule; the first solution CP-SAT reported was the hint in 399, the incumbent's objective was at most the hint's in 399 and strictly below it in 290. Without a complete greedy schedule (greedy left a job unscheduled) CP-SAT ran without a hint.
Warm vs cold, per instance (integer objective, 480 instances with a schedule in both runs): warm lower in 89, higher in 56, equal in 335; a warm start changes the search path, so a time-limited warm incumbent can be above the cold one while never above greedy's. The 81 instances without a hint are identical to the cold run in 81.

| jobs | contention | slack | cold gap % [95% CI] | warm gap % [95% CI] | cold OPTIMAL / FEASIBLE | warm OPTIMAL / FEASIBLE |
|---|---|---|---|---|---|---|
| 25 | med (0.9) | med (1) | 1.84 [0.74, 3.13] | 1.84 [0.74, 3.13] | 30 / 0 | 30 / 0 |
| 25 | med (0.9) | loose (3) | 3.74 [2.01, 5.83] | 3.74 [2.01, 5.83] | 30 / 0 | 30 / 0 |
| 25 | high (1.3) | med (1) | 6.04 [2.98, 9.72] n=19 | 6.04 [2.98, 9.72] n=19 | 30 / 0 | 30 / 0 |
| 25 | high (1.3) | loose (3) | 5.11 [3.10, 7.61] | 5.11 [3.10, 7.61] | 30 / 0 | 30 / 0 |
| 100 | med (0.9) | med (1) | 1.14 [0.44, 1.98] n=28 | 1.13 [0.44, 1.97] n=28 | 25 / 5 | 26 / 4 |
| 100 | med (0.9) | loose (3) | 2.33 [1.25, 3.55] | 2.38 [1.29, 3.60] | 23 / 7 | 24 / 6 |
| 100 | high (1.3) | med (1) | 4.52 [2.14, 7.44] n=18 | 4.54 [2.14, 7.46] n=18 | 17 / 13 | 17 / 13 |
| 100 | high (1.3) | loose (3) | 4.54 [2.37, 6.98] | 4.71 [2.78, 6.93] | 12 / 18 | 12 / 18 |
| 250 | med (0.9) | med (1) | 1.92 [0.73, 3.42] n=28 | 1.91 [0.73, 3.40] n=28 | 21 / 9 | 21 / 9 |
| 250 | med (0.9) | loose (3) | 0.42 [-0.07, 0.90] | 0.73 [0.44, 1.07] | 14 / 16 | 15 / 15 |
| 250 | high (1.3) | med (1) | 3.31 [1.13, 5.61] n=6 | 3.32 [1.13, 5.62] n=6 | 7 / 23 | 8 / 22 |
| 250 | high (1.3) | loose (3) | 2.98 [1.48, 4.82] | 3.29 [1.92, 5.06] | 5 / 25 | 5 / 25 |
| 500 | med (0.9) | med (1) | 1.01 [0.49, 1.62] n=25 | 1.00 [0.48, 1.61] n=25 | 14 / 16 | 15 / 15 |
| 500 | med (0.9) | loose (3) | 1.49 [0.29, 2.81] | 2.01 [1.00, 3.19] | 10 / 20 | 11 / 19 |
| 500 | high (1.3) | med (1) | 4.69 [2.23, 7.47] n=5 | 4.79 [2.32, 7.53] n=5 | 1 / 29 | 1 / 29 |
| 500 | high (1.3) | loose (3) | 2.79 [1.78, 3.78] | 2.91 [1.92, 4.01] | 3 / 27 | 3 / 27 |

**Experiment D, warm start: longer time limit.** In 500-job cells where more than 50 % of CP-SAT solves stopped at the deterministic limit (30), the first 10 instances were solved again with a limit of 300; gap on the instances paired at both limits, % [bootstrap 95% CI]:

| window | cell | status at longer limit | paired | gap, standard limit | gap, longer limit | change, pp |
|---|---|---|---|---|---|---|
| winter | 500 jobs, high, loose | FEASIBLE 10 | 10 | 2.24 [1.00, 3.73] | 2.55 [1.27, 4.10] | 0.31 [0.20, 0.42] |
| winter | 500 jobs, high, med | FEASIBLE 10 | 1 | 9.68 (n<2) | 9.82 (n<2) | 0.14 (n<2) |
| winter | 500 jobs, med, loose | FEASIBLE 3, OPTIMAL 7 | 10 | 2.19 [0.56, 4.65] | 2.36 [0.58, 5.06] | 0.17 [0.00, 0.39] |

**Experiment E: greener-grid sensitivity. Stylized sensitivity, not a forecast.** Each window's CI is rescaled around its window mean, ci' = mean + factor x (ci - mean): the mean is kept and the variation shrinks (25 jobs, oracle CI, N = 30 per cell). CP-SAT savings vs ASAP, % [bootstrap 95% CI] (cells where ASAP met every deadline):

| window | contention | slack | factor 1 | factor 0.75 | factor 0.5 | factor 0.25 |
|---|---|---|---|---|---|---|
| winter | med (0.9) | med (1) | 10.75 [8.42, 13.17] | 7.88 [6.18, 9.68] | 5.19 [4.05, 6.40] | 2.59 [2.00, 3.18] |
| winter | med (0.9) | loose (3) | 21.37 [17.42, 25.57] | 15.76 [12.78, 19.06] | 10.46 [8.40, 12.72] | 5.26 [4.19, 6.52] |
| summer | med (0.9) | med (1) | 11.80 [9.58, 14.26] | 8.64 [6.99, 10.40] | 5.71 [4.61, 6.88] | 2.85 [2.29, 3.45] |
| summer | med (0.9) | loose (3) | 26.15 [21.91, 30.63] | 19.35 [16.07, 22.81] | 12.90 [10.52, 15.35] | 6.51 [5.26, 7.82] |

Gap of greedy over CP-SAT, % [bootstrap 95% CI]:

| window | contention | slack | factor 1 | factor 0.75 | factor 0.5 | factor 0.25 |
|---|---|---|---|---|---|---|
| winter | med (0.9) | med (1) | 0.52 [0.17, 0.96] | 0.35 [0.11, 0.64] | 0.21 [0.07, 0.39] | 0.10 [0.03, 0.18] |
| winter | med (0.9) | loose (3) | 3.54 [2.14, 5.11] | 2.46 [1.47, 3.59] | 1.54 [0.92, 2.26] | 0.74 [0.44, 1.07] |
| winter | high (1.3) | med (1) | 1.96 [0.81, 3.24] | 1.37 [0.57, 2.28] | 0.86 [0.36, 1.45] | 0.41 [0.17, 0.69] |
| winter | high (1.3) | loose (3) | 5.98 [4.41, 7.70] | 4.27 [3.12, 5.55] | 2.76 [1.99, 3.63] | 1.35 [0.96, 1.80] |
| summer | med (0.9) | med (1) | 1.42 [0.61, 2.37] | 0.98 [0.42, 1.65] | 0.61 [0.27, 1.04] | 0.29 [0.12, 0.51] |
| summer | med (0.9) | loose (3) | 4.79 [3.30, 6.37] | 3.26 [2.23, 4.38] | 2.04 [1.39, 2.74] | 0.96 [0.65, 1.31] |
| summer | high (1.3) | med (1) | 2.07 [0.98, 3.31] | 1.58 [0.74, 2.56] | 0.94 [0.45, 1.50] | 0.47 [0.22, 0.77] |
| summer | high (1.3) | loose (3) | 8.17 [6.24, 10.32] | 5.73 [4.34, 7.29] | 3.60 [2.69, 4.62] | 1.71 [1.28, 2.20] |

**Does the solver pay for its own carbon?** Grams saved over greedy minus an estimate of the grams the solver emits (15 W per core is an assumption, not a measurement). Number of cells in which the mean net saving is above zero (pays), contains zero (unclear) or is below zero (does not pay: CP-SAT saves practically nothing there). `results/fig_payoff.pdf` shows solve time against the gap to greedy for the four runs with synthetic jobs.

| run | cells | pays | unclear | does not pay | no data | crossover cells that pay |
|---|---|---|---|---|---|---|
| B, winter | 45 | 23 | 7 | 10 | 5 | 23 of 23 |
| B, summer | 45 | 22 | 4 | 14 | 5 | 22 of 22 |
| D, cold | 16 | 15 | 1 | 0 | 0 | 15 of 15 |
| D, warm start | 16 | 16 | 0 | 0 | 0 | 16 of 16 |
| B on trace jobs, winter | 45 | 15 | 8 | 20 | 2 | 15 of 15 |
| B on trace jobs, summer | 45 | 16 | 6 | 21 | 2 | 16 of 16 |

**Experiment B with jobs from a real cluster.** The same grid with durations, GPU requests and submission times from the Alibaba GPU cluster trace 2020. By the pre-registered rule the synthetic finding **replicates**: with high contention, loose slack and at least 100 jobs CP-SAT beats greedy in 6 of 6 cells after Holm's correction. The gaps are smaller, though: over all cells the trace gap is clearly below the synthetic one in 30 of 79 and clearly above it in 0. Mean gap, %:

| window | jobs | gap on trace jobs | gap on synthetic jobs | difference, points [95% CI] |
|---|---|---|---|---|
| winter | 100 | 3.26 (n=30) | 6.03 (n=29) | -2.78 [-4.82, -0.77] |
| winter | 250 | 3.34 (n=30) | 5.59 (n=29) | -2.25 [-3.97, -0.49] |
| winter | 500 | 4.57 (n=30) | 6.34 (n=30) | -1.76 [-3.69, 0.19] |
| summer | 100 | 3.22 (n=29) | 7.68 (n=30) | -4.46 [-6.48, -2.38] |
| summer | 250 | 5.04 (n=29) | 6.74 (n=30) | -1.70 [-3.72, 0.57] |
| summer | 500 | 3.40 (n=29) | 6.87 (n=30) | -3.47 [-5.49, -1.51] |

Crossover cells of 45 with at least 10 paired instances (after Holm's correction): winter 15 (9); summer 16 (12).

Experiment A at slack 5 on trace jobs, CP-SAT savings vs ASAP, %: winter 24.91 [20.25, 30.02] (oracle), 23.65 [19.04, 28.56] (forecast ⚠), 9.63 [1.92, 16.46] (persistence ⚠); summer 29.13 [24.59, 33.35] (oracle), 28.09 [23.53, 32.43] (forecast ⚠), 17.21 [11.96, 22.43] (persistence ⚠). The two hypotheses (savings above zero; ordered oracle, forecast, persistence) are met in both windows. Forecast and persistence rows use information from after the decision, as above.

**Experiment B on trace jobs: longer time limit.** In 500-job cells where more than 50 % of CP-SAT solves stopped at the deterministic limit (30), the first 10 instances were solved again with a limit of 300; gap on the instances paired at both limits, % [bootstrap 95% CI]:

| window | cell | status at longer limit | paired | gap, standard limit | gap, longer limit | change, pp |
|---|---|---|---|---|---|---|
| winter | 500 jobs, high, loose | FEASIBLE 6, OPTIMAL 4 | 10 | 3.89 [1.94, 6.21] | 4.12 [2.24, 6.36] | 0.22 [0.03, 0.47] |
| winter | 500 jobs, high, med | FEASIBLE 4, OPTIMAL 6 | 5 | 1.07 [0.07, 2.44] | 1.08 [0.08, 2.44] | 0.02 [0.00, 0.05] |
| summer | 500 jobs, high, loose | FEASIBLE 7, OPTIMAL 3 | 9 | 0.75 [-2.75, 3.08] | 2.56 [1.83, 3.38] | 1.81 [0.06, 5.23] |
| summer | 500 jobs, high, med | FEASIBLE 6, OPTIMAL 4 | 4 | 3.18 [1.55, 4.79] | 3.18 [1.55, 4.80] | 0.00 [0.00, 0.01] |

The largest change of a mean (summer, high, loose) comes almost entirely from one of its 9 pairs, whose gap goes from -12.35 to 3.07 %; the other gaps change by at most 0.29 points.

**CP-SAT against stronger heuristics.** The same instances, compared with the best of greedy, greedy in 32 random job orders, and a local search from greedy's schedule. By the pre-registered rule CP-SAT's advantage **partly survives**: with high contention, loose slack and at least 100 jobs it stays ahead in 11 of 12 cells after Holm's correction, by much less than against greedy alone. Mean gap in those cells, % [bootstrap 95% CI] (the intervals against greedy differ slightly from those above: same gaps, another seeded bootstrap draw):

| run | jobs | gap to greedy | gap to the best heuristic |
|---|---|---|---|
| B, winter | 100 | 6.03 [4.57, 7.79] n=29 | 1.90 [1.31, 2.78] |
| B, winter | 250 | 5.59 [4.58, 6.76] n=29 | 1.18 [0.97, 1.40] |
| B, winter | 500 | 6.34 [5.05, 7.79] | 1.41 [0.95, 2.03] |
| B, summer | 100 | 7.68 [6.32, 9.15] | 2.45 [1.87, 3.08] |
| B, summer | 250 | 6.74 [5.90, 7.62] | 1.65 [1.33, 2.01] |
| B, summer | 500 | 6.87 [5.73, 8.16] | 1.43 [1.12, 1.81] |
| B on trace jobs, winter | 100 | 3.26 [2.02, 4.60] | 0.68 [0.35, 1.08] |
| B on trace jobs, winter | 250 | 3.34 [2.13, 4.71] | 0.62 [0.30, 0.93] |
| B on trace jobs, winter | 500 | 4.57 [3.20, 6.05] | 1.24 [0.70, 1.84] |
| B on trace jobs, summer | 100 | 3.22 [1.82, 4.74] n=29 | 0.36 [0.14, 0.65] |
| B on trace jobs, summer | 250 | 5.04 [3.23, 7.16] n=29 | 0.85 [0.44, 1.31] |
| B on trace jobs, summer | 500 | 3.40 [1.74, 4.96] n=29 | 0.14 [-1.27, 1.03] |

Crossover cells of 45 with at least 10 paired instances (after Holm's correction), against greedy and against the best heuristic: B, winter: 21 (17) and 22 (17); B, summer: 21 (16) and 22 (15); B on trace jobs, winter: 15 (9) and 13 (7); B on trace jobs, summer: 16 (12) and 14 (8).

The advantage is not limited to loose slack. With high contention, *medium* slack and at least 100 jobs, outside the key cells, the gap to the best heuristic is 1.10 to 1.48 % on synthetic jobs (8 to 19 pairs per cell; ahead after Holm's correction in 3 of 6 cells) and 0.80 to 2.18 % on trace jobs (24 to 28 pairs per cell; ahead after Holm's correction in 6 of 6 cells). Instances in which no heuristic places every job have no gap. At *medium* contention, with medium or loose slack and as many jobs, it is 0.28 to 1.10 % on synthetic jobs (30 pairs per cell; ahead after Holm's correction in 12 of 12 cells) and 0.01 to 0.70 % on trace jobs (30 pairs per cell; ahead after Holm's correction in 3 of 12 cells).

The local search stopped at its limit of 200,000 moves in most instances of the largest synthetic cells above: 27 of 30 (B, winter), 28 of 30 (B, summer). With more moves it might close more of the gap there.

**Experiment F: online, with trace arrivals and issued forecasts.** Jobs arrive over the day; in every slot the waiting jobs are planned again, knowing only what had arrived and the newest forecast issued by then. CP-SAT saves carbon against running immediately (CI above zero in 24 of 24 cells), but after Holm's correction it is ahead of the best heuristic in 0 of 24. Without the correction the CI of the gap is above zero in 1 cell and below zero in 3. By the pre-registered rule exact re-planning **does not pay off** online. The four cells with high contention, loose slack and at least 100 jobs, % [bootstrap 95% CI]:

| window | jobs | savings: greedy | savings: best heuristic | savings: CP-SAT | savings: offline oracle | gap of CP-SAT to the best heuristic | late jobs: run immediately / greedy / best heuristic / CP-SAT |
|---|---|---|---|---|---|---|---|
| summer_2023 | 100 | 8.95 [4.66, 12.98] | 10.19 [6.69, 13.72] | 10.22 [6.75, 13.84] | 16.89 [13.52, 20.35] | 0.02 [-0.07, 0.14] | 18 / 7 / 2 / 2 |
| summer_2023 | 250 | 13.09 [8.72, 17.51] | 13.19 [8.80, 17.76] | 13.29 [8.87, 17.67] | 19.29 [15.55, 22.94] | 0.10 [-0.01, 0.22] | 6 / 0 / 1 / 0 |
| winter_2023 | 100 | 14.13 [8.97, 19.63] | 15.02 [10.58, 20.03] | 15.22 [10.92, 20.15] | 21.90 [17.16, 27.05] | 0.20 [-0.20, 0.59] | 18 / 11 / 11 / 10 |
| winter_2023 | 250 | 14.89 [9.11, 20.89] | 16.83 [11.76, 22.30] | 17.51 [12.50, 22.80] | 22.87 [18.36, 27.61] | 0.72 [0.09, 1.54] | 6 / 11 / 7 / 0 |

N = 30 per cell. The oracle knows all jobs and the actual intensity in advance. In 89 of 720 instances (11 of 120 in the cells with high contention, loose slack and at least 100 jobs) CP-SAT emitted more than running immediately. The offline oracle stopped at its time limit in 38 of these 120 instances, so the regret against it is a lower bound. Late jobs can occur although every job could have been on time: a policy that waits for a cleaner hour can lose the capacity to a later arrival. All cells, regret and re-plan times: `results/SUMMARY.md`.

**Experiment G: scaling** (contention 1.3, slack 3, winter; 4 single-thread solves at a time, times depend on the machine; figure: `results/fig_scaling.pdf`).

| jobs from | jobs | CP-SAT median s | p95 s | greedy median s | proven optimal | gap to greedy, % [95% CI] |
|---|---|---|---|---|---|---|
| synthetic | 50 | 13.77 | 77.67 | 0.0017 | 26 of 30 | 6.27 [4.81, 8.12] |
| synthetic | 100 | 70.01 | 123.98 | 0.0036 | 16 of 30 | 5.72 [4.77, 6.73] |
| synthetic | 250 | 173.84 | 237.58 | 0.0093 | 8 of 30 | 6.23 [4.66, 8.04] |
| synthetic | 500 | 233.10 | 288.85 | 0.0199 | 3 of 30 | 6.28 [4.80, 8.00] |
| synthetic | 1000 | 318.62 | 373.08 | 0.0386 | 1 of 30 | 7.50 [6.02, 9.14] n=29 |
| trace | 50 | 1.98 | 48.39 | 0.0016 | 29 of 30 | 5.57 [3.00, 8.72] |
| trace | 100 | 7.29 | 95.38 | 0.0031 | 27 of 30 | 2.74 [1.78, 3.76] |
| trace | 250 | 166.42 | 298.10 | 0.0091 | 13 of 30 | 2.05 [1.18, 2.99] |
| trace | 500 | 197.54 | 419.90 | 0.0178 | 6 of 30 | 3.23 [1.75, 4.91] |
| trace | 1000 | 252.75 | 374.82 | 0.0380 | 8 of 30 | 3.51 [1.69, 5.76] |

CP-SAT's schedule emitted more than greedy's in 0 of 149 pairs with synthetic jobs and in 6 of 150 pairs with trace jobs (6 of them stopped at the time limit; lowest gap -4.17 %).

<!-- RESULTS:END -->

## 5. Reproduce

Requires Python >= 3.11 and [uv](https://docs.astral.sh/uv/). The first steps
download the data: the GB series (one request per second), three files of the
cluster trace and nine files of the forecast archive (sizes in `DATASETS.md`).
The experiments then take more than a day on a laptop with 8 workers, most of it
Experiment B on both job types and Experiment D (per-solve wall times and the worker count are
recorded in the results files). An interrupted run continues from its saved solves if
the experiment is started again without `--fresh`.

Test suite: <!-- TESTS:BEGIN (generated from results/test_counts.json) -->161 test functions, 1220 parametrized cases<!-- TESTS:END -->.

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

`reproduce.sh` runs: fetch (only missing files) -> trace jobs -> Experiments B, A, C, D, E ->
B and A on trace jobs -> A and C with issued forecasts -> stronger heuristics -> online ->
scaling -> figures -> test counts -> `results/SUMMARY.md` and the generated blocks of this README. Results do not
depend on the number of worker processes or on the Python version (3.11 and
3.13 compared on one machine); only wall-clock times do. The API
can revise historical values, so a fresh download may differ from the files
used here: compare its SHA-256 with `DATASETS.md`.

## 6. Limitations

- **Average, not marginal, intensity.** The API reports the average intensity of the GB generation mix. Shifting load changes which plant runs at the margin, which this study does not model.
- **Workloads.** In the synthetic workload, durations, releases, power and GPU demand are drawn from round-number distributions (`docs/workloads.md`). The Experiment D job mix (training / batch / ETL) and its power ranges are assumptions too. The trace jobs have real durations, GPU requests and submission times, but the trace has no deadlines and no power: slack, power per GPU and cluster size are assumptions there as well, and it is one cluster in one two-month period.
- **Fixed-duration, non-preemptive, independent jobs** with constant power; no precedence, no pausing, no speed scaling.
- **Single region (GB)**, no spatial shifting or price arbitrage, and **two periods of about 90 days per season** (winter 2025-26 and summer 2026; for issued forecasts and the online experiment summer 2023 and winter 2023-24). Experiment B runs the same jobs on winter 2025-26 and summer 2026. A day with any missing or zero actual intensity is dropped whole; the days used per window are stated with the results above.
- **No live execution.** Jobs are never run; carbon is computed from the data. Every scheduler knows the exact duration of a job once it has arrived.
- **Online and offline results use different carbon data.** Forecasts by issue time exist only for the 2023 windows, so the step from the offline gaps to the online gaps is not a controlled comparison. The online policies plan with one forecast; none models its uncertainty or future arrivals.
- **The best heuristic is the best of three simple ones**, chosen per instance. A better one, or a local search with more moves, may close more of the gap.
- **Oracle mode is an upper bound.** Experiments B, D, E and G and the oracle rows of A and C schedule with perfect knowledge of the actual CI.
- **The baseline is a modelling assumption.** Savings depend on which carbon-unaware counterfactual is assumed (Experiment C); there is no single "true" baseline.
- **The forecast rows of Experiments A and C are optimistic.** They use the forecast that the API returns for past slots. The API overwrites its forecasts, and a comparison with archived snapshots shows that this value is the last version, not one a scheduler could have had when it planned. The persistence rows have the same kind of problem: they use the intensity 24 hours before each slot, but all jobs are planned at the start, so for slots more than a day ahead those values were not known yet either. The rerun with archived forecasts (`docs/preregistration.md`, section 4; results above) shows clearly smaller savings and is the realistic case. It covers two other windows, because no archive exists for winter 2025-26, so it corrects the size of the effect, not the individual rows. No other forecaster was tried.
- **Null and weak findings.** With tight slack, or when capacity does not bind, CP-SAT and greedy give the same or practically the same carbon (Experiment B). Low contention does not mean that capacity never binds: contention is defined on the schedule that starts every job at its release, so with loose slack and many synthetic jobs capacity binds once the jobs crowd into the cleanest hours, and gaps appear there too. Persistence forecasts in winter give the weakest savings, with confidence intervals that reach zero at the largest slack and individual instances that emit more than ASAP (Experiment A). Some tight-slack Experiment B cells clear the crossover rule with mean gaps far below any practical significance (see the crossover table above).
- **Time-limited solves.** In the larger cells under medium or high contention with medium or loose slack, many CP-SAT solves stop at the deterministic time limit with a feasible, not proven optimal, schedule. Where CP-SAT hit its time limit (FEASIBLE), the reported gap is a lower bound. On synthetic jobs a tenfold limit hardly changes it; on trace jobs in summer one instance of the largest cell goes from far worse than greedy to better, which changes that cell's mean clearly (tables of the longer time limit above). The OPTIMAL and FEASIBLE counts behind every crossover cell are in `results/SUMMARY.md`; for Experiment B in winter and Experiment D also above.
- **"Never worse than greedy" holds only where CP-SAT proves optimality and plans on the actual intensity.** With forecasts, a plan that is optimal for the forecast can emit more than greedy's. In Experiment B on synthetic jobs (one resource) no paired instance had CP-SAT above greedy in either season. On trace jobs this happened in a few time-limited instances of Experiments B and G (negative gaps, counted in `results/SUMMARY.md`). In Experiment D (job mix, two resources) most larger solves stop at the time limit, some far above their proven bound, and in some of those time-limited instances CP-SAT's schedule emitted more than greedy's (negative gaps, counted in the results above). With a tenfold longer limit on a subset, most of those solves were still unproven, and the mean gap rose by up to about half a percentage point (table of the longer time limit above).
- **Selection in some cells.** Where greedy fails to place every job, those instances have no gap value; the gap in those cells uses the remaining instances only and is shown with its smaller n.
- **Wiesner-style baseline.** A re-implementation from the paper text, not the authors' code. It ignores capacity as the paper does, so its lower carbon under contention comes from exceeding capacity (and, when interrupting, from splitting jobs with no checkpoint cost); it is a reference point, not a feasible schedule.
- **Greener-grid sensitivity is stylized, not a forecast.** Experiment E rescales one observed trace around its mean. A real greener grid would also change the mean and the daily shape. Because the rescaling is affine, it can change which schedule is cheapest only through cost rounding and ties; most CP-SAT and greedy schedules are identical across factors (counts in `results/SUMMARY.md`), and the change is mainly in how much is saved.
- **Runtime** is single-thread CP-SAT only; wall times were measured with several solves running at once (the worker count is recorded in each results file) and depend on the machine and its load. A second full run on the same laptop gave the same solver status, objective and carbon in every instance, but very different wall times: CP-SAT took less time in most experiments and more in one, partly with other worker counts. Read the times as rough indications only.

## 7. Related work

All entries below still need to be checked against the publisher's page. [VERIFY] Results of a DOI and publisher check: `docs/citations.md`.

1. P. Wiesner, I. Behnke, D. Scheinert, K. Gontarska, L. Thamsen. "Let's Wait Awhile: How Temporal Workload Shifting Can Reduce Carbon Emissions in the Cloud." ACM/IFIP Middleware 2021. Temporal shifting of delay-tolerant jobs using grid-intensity forecasts. [VERIFY]
2. T. Sukprasert, A. Souza, N. Bashir, D. Irwin, P. Shenoy. "On the Limitations of Carbon-Aware Temporal and Spatial Workload Shifting in the Cloud." EuroSys 2024. Bounds on what shifting can achieve. [VERIFY]
3. T. Sukprasert, N. Bashir, A. Souza, D. Irwin, P. Shenoy. "On the Implications of Choosing Average versus Marginal Carbon Intensity Signals on Carbon-aware Optimizations." ACM e-Energy 2024. Why the average-vs-marginal limitation above matters. [VERIFY]
4. W. A. Hanafy, Q. Liang, N. Bashir, D. Irwin, P. Shenoy. "CarbonScaler: Leveraging Cloud Workload Elasticity for Optimizing Carbon-Efficiency." Proc. ACM on Measurement and Analysis of Computing Systems (SIGMETRICS), 2023. Elastic scaling instead of fixed-size jobs. [VERIFY]
5. A. Radovanovic et al. "Carbon-Aware Computing for Datacenters." IEEE Transactions on Power Systems, 2023. Production-scale temporal shifting with capacity curves. [VERIFY]
6. R. Bostandoost, W. A. Hanafy, A. Lechowicz, N. Bashir, P. Shenoy, M. Hajiesmaili. "Data-driven Algorithm Selection for Carbon-Aware Scheduling." ACM SIGEnergy Energy Informatics Review, 2024. Closest in spirit to this study's question. [VERIFY]
7. Google OR-Tools, Google LLC, v9.15. Software; CP-SAT solver, https://developers.google.com/optimization/cp/cp_solver. [VERIFY]
8. A. Bruce, L. Ruff, J. Kelloway, F. MacMillan, A. Rogers. "Carbon Intensity Forecast Methodology." National Grid ESO (now NESO), January 2021. Source of the forecast and actual series used here. [VERIFY]

Source of the cluster trace: Q. Weng et al. "MLaaS in the Wild: Workload Analysis and Scheduling in Large-Scale Heterogeneous GPU Clusters." USENIX NSDI 2022. The paper that describes the trace. [VERIFY]

## 8. Citation

If you use this code, cite it via `CITATION.cff` (GitHub shows a "Cite this
repository" button), or:

```bibtex
@software{nalawade_carbon_aware_scheduling_cpsat,
  author  = {Nalawade, Tanishq},
  title   = {carbon-aware-scheduling-cpsat: CP-SAT vs greedy carbon-aware scheduling on GB grid data},
  version = {0.4.0},
  year    = {2026},
  note    = {Paper in preparation, not submitted}
}
```

## Development

Code was developed with AI coding assistance; every reported number is generated by the scripts in this repository and reproducible with reproduce.sh.

The results files of Experiments A, B, C and E record git commit `eef8105` (eef8105ed2766e809e07a9bbae055f4e4667e271). Commit messages were edited before publication, which renamed that commit to `e10e82f` (e10e82f7ff43bcd3222d681a2636a5c3d84a4d20) with identical content; the code fingerprint recorded in those files (`0879769d503abb4abc1bff8bc6feba7467afbf0fc5b3ac9da3b1a4c6da22678d`) still matches the code at that commit. Experiment D (cold and warm start) was run at `9076b6b` (9076b6b803133dd6b8ede14e7287f99779d38fff), after the edit. The cell averages of Experiments B and D were later switched from Python's built-in `sum`, whose last digits depend on the Python version, to an exactly rounded sum; the recorded values did not change, and a test rebuilds them from the recorded instances. The experiments added in 0.4.0 record the commit they were run at in their results files. Where a run was interrupted and continued (Experiment B on trace jobs in summer, Experiment G on trace jobs), `created_utc` is the time of the last start, and the recorded number of workers is that of the last part.

## Repository layout

| Path | Contents |
|---|---|
| `src/` | model, schedulers (`scheduler/cpsat.py`, `greedy.py`, `heuristics.py`, `asap.py`, `wiesner.py`, `params.py`), online simulator (`online.py`), issued forecasts (`issued.py`), baselines, metrics, generators (single type, job mix, trace jobs), seeds, data loader; standard library + OR-Tools only |
| `experiments/` | `exp_crossover.py` (B, D and G), `exp_slack.py` (A), `exp_baseline.py` (C), `exp_sensitivity.py` (E), `exp_heuristics.py`, `exp_online.py` (F), `analysis_bd.py`, `config.yaml`, plots |
| `scripts/` | `fetch_gb.py`, `fetch_trace.py`, `fetch_forecasts.py`, `extract_trace.py`, `check_forecast_vintage.py`, `count_tests.py`, `make_summary.py`, `banned_terms.sh` / `.ps1` |
| `tests/` | pytest suite (deadline, capacity, CP-SAT <= greedy, determinism, baselines, metrics, data loader, experiment summaries); counts in section 5 |
| `results/` | JSON results, figures, `SUMMARY.md` |
| `data/sample/` | 7-day sample of the GB data used by the tests |
| `docs/` | `preregistration.md`, `extraction_audit.md`, `workloads.md`, `citations.md`, `related_work_notes.md` |

## Licence and data

Code: Apache-2.0 (`LICENSE`). Data: NESO GB Carbon Intensity API (CC BY 4.0), Alibaba GPU
cluster trace 2020 (CC BY 4.0) and an archive of NESO forecasts by issue time (MIT);
attribution in `NOTICE`, details in `DATASETS.md`, which also says which of these licences the author has
confirmed. No other data source is used.
