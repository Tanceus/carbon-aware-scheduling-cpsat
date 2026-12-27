# Pre-registration

Each experiment or analysis added after version 0.3.0 is specified here and committed
**before** its code produces a result. A specification is never edited after its results
exist; anything done differently is listed under "Deviations" of that section. Results are
reported whatever they show.

## 1. Secondary analyses of the recorded Experiment B and D results

Written 2026-12-27.

**What was already known.** These are not new experiments: no solver is run. The gaps, their
confidence intervals, the crossover counts and the solve times of Experiments B and D were
recorded and published in earlier versions. The analyses below are therefore *secondary*:
their definitions are fixed before they are computed, but the data had been seen. What had not
been computed when this was written: any grams-saved-versus-solver-grams comparison, any p-value.

**Data.** `results/exp_b_crossover.json` (winter), `exp_b_crossover_summer.json`,
`exp_d_scale.json` (cold) and `exp_d_scale_warm.json`. Every cell and every instance; no
exclusions, including solves whose wall time is inflated because the machine was suspended.

### 1a. Does the solver pay for its own carbon?

- **Question.** In which cells does CP-SAT save more carbon over greedy than its own computation
  emits?
- **Hypotheses.** (i) In crossover cells the grams saved exceed the grams emitted by the solver.
  (ii) In cells where the mean gap is zero they do not, because nothing is saved.
- **Solver carbon of one instance.** `cpsat.wall_s / 3.6e6 * W * m` grams, with `wall_s` in
  seconds (model building plus solve), `W` in watts and `m` the window's mean carbon intensity in
  g/kWh (`window_mean_ci` in `results/exp_e_sensitivity.json`).
  - CPU time was not recorded. The solver uses one thread, so wall time is an **upper bound** on
    its CPU-seconds; it was measured with 8 solves running at once. The solver's cost is therefore
    overstated, not understated.
  - `W` = 15 W per core is an **assumption**, not a measurement. It leaves out idle power, cooling
    and memory. Greedy's own time is not subtracted.
- **Grams saved on one instance.** `greedy.carbon_g - cpsat.carbon_g`, on paired instances (both
  schedulers placed every job).
- **Metrics per cell.** Median, 95th percentile and maximum of `wall_s` over all instances; over
  paired instances the mean grams saved, mean solver grams, and mean net saving (saved minus
  solver) with a percentile bootstrap 95 % CI (10,000 resamples, fixed seed per cell); the
  break-even power, i.e. the watts per core at which total solver grams equal total grams saved
  (undefined when nothing is saved).
- **Classification.** "pays" if the CI of the net saving is above zero, "does not pay" if it is
  below zero, "unclear" if it contains zero, "no data" with fewer than two paired instances.
- **Success criterion.** Descriptive. The count of cells in each class is reported for each of the
  four result files, next to the crossover counts. No threshold decides success.

### 1b. Crossover counts with a correction for multiple cells

- **Question.** How many crossover cells remain when the family of cells is tested jointly?
- **Test.** One-sided sign-flip randomization test on the paired gaps of a cell. Null hypothesis:
  the gap distribution is symmetric about zero. Statistic: the mean gap. Gaps of exactly zero do
  not change under a sign flip and carry no evidence.
  - Up to 16 non-zero gaps: exact, all sign patterns enumerated.
  - More than 16: 100,000 seeded random sign patterns; p = (1 + patterns with a mean at least as
    large as observed) / (1 + patterns).
  - All gaps zero: p = 1.
- **Level.** 0.025 one-sided, which matches the crossover rule (lower bound of a two-sided 95 % CI
  above zero).
- **Why not the bootstrap itself.** With very few paired instances the percentile bootstrap calls
  a cell a crossover as soon as all its gaps are positive. The sign-flip test cannot: with `k`
  non-zero gaps its smallest p-value is `2^-k`.
- **Correction.** Holm's step-down method. One family per result file: all its cells with at least
  two paired instances (cells below that have no confidence interval and cannot be crossovers).
- **Metrics.** For each result file, and for at least 2 and at least 10 paired instances: cells
  that meet the crossover rule (unadjusted, as published); of those, cells with unadjusted
  p <= 0.025; of those, cells with Holm-adjusted p <= 0.025. The family is the same for both
  thresholds.
- **Expected outcome.** Fewer crossovers after adjustment, with the losses in tight-slack cells and
  in cells with few paired instances.
- **Success criterion.** Descriptive. Adjusted counts are printed next to the unadjusted ones
  whatever they are; the published crossover rule is not changed.

### Deviations

None.

## 2. Trace jobs: Experiments B and A with a real cluster workload

Written 2026-12-27.

**What was already known.** All results of versions up to 0.3.0 and of section 1, which use synthetic
jobs. The trace itself had been inspected (`results/trace_workload.json`: distributions of run time,
GPU request and submission hour, and the realised contention of the sampled instances), and the
filters were chosen from those distributions. **No scheduler had been run on any trace job** when this
was written.

**Data.** Alibaba GPU cluster trace 2020, mapped to jobs as described in `docs/workloads.md`; settings
`trace`, `exp_b_trace` and `exp_a_trace` in `experiments/config.yaml`. Carbon intensity, solver
settings and time limits are those of Experiments A and B.

**Instances.** One instance is `n` jobs drawn without replacement from one random trace day. Slot 0 is
midnight. The start in the carbon data is a random midnight on the same weekday, with 00:00 in the
trace's local time placed at 00:00 UTC. Instance `i` of a job count has the same jobs in every
contention and slack cell and in both windows.

### 2a. Experiment B on trace jobs

- **Question.** Does the advantage of CP-SAT over greedy found with synthetic jobs also appear with
  real durations, GPU requests and submission times?
- **Grid.** As in Experiment B: 4, 25, 100, 250 and 500 jobs; contention 0.5, 0.9 and 1.3; slack 0.25,
  1 and 3; 30 instances per cell; winter and summer. CP-SAT is not warm-started, as in Experiment B.
  The longer-limit rule is the same.
- **Metrics.** Those of Experiment B: mean gap with bootstrap 95 % CI, crossover counts with at least 2
  and at least 10 paired instances, solver status counts, instances where greedy fails to place every
  job, negative gaps. In addition the two analyses of section 1 (solver carbon; Holm-adjusted counts,
  one family per window), and per cell the trace mean gap minus the synthetic mean gap, with a
  bootstrap 95 % CI of the difference of two independent means (10,000 resamples).
- **Hypotheses.**
  1. The three cells with high contention, loose slack and at least 100 jobs are crossovers after
     Holm's correction, in both windows (six cells).
  2. At low contention with tight or medium slack the mean gap is below 0.1 % in every cell.
  3. No proven-optimal CP-SAT schedule emits more than greedy's.
  4. No direction is predicted for the difference between trace and synthetic gaps. The trace has
     many small jobs, which fill gaps easily, but also a few very large ones, which are hard to place.
- **Success criterion.** The synthetic finding *replicates* if all six cells of hypothesis 1 hold,
  *partly replicates* if some do, and *does not replicate* if none does. The word is used in the paper
  as defined here, whatever the outcome.

### 2b. Experiment A headline on trace jobs

- **Question.** How much carbon does shifting save against ASAP when jobs come from the trace, and how
  much of it survives with a forecast instead of the actual intensity?
- **Grid.** Slack 5 only; 25 jobs; contention 0.9; oracle, forecast and persistence information; CP-SAT,
  greedy and the two Wiesner-style strategies; 30 instances in each window.
- **Metrics.** Those of Experiment A: savings against ASAP on actual intensity with bootstrap 95 % CI,
  instances with negative savings, late jobs of ASAP.
- **Hypotheses.** (i) CP-SAT's savings with oracle and with forecast information have a CI above zero in
  both windows. (ii) Mean savings are ordered oracle >= forecast >= persistence in both windows.
- **Success criterion.** (i) and (ii) are reported as met or not met, per window.

### Execution

- Before the full run, a timing probe solves some of the instances and prints solver time and status
  only; gaps are neither computed nor shown. If the estimate for all runs of this section is above 36
  hours, the run does not start and a smaller grid is proposed instead.
- Nothing is excluded after the fact. A solve that is slowed down because the machine slept is kept.
- Timing probe, 2026-12-27, before the run: 54 solves with a deterministic limit of 1.5; only time and
  status were printed. Upper bound for all runs of this section with 8 workers: about 34 hours, below
  the 36 hour limit, so the full grid runs.

### Deviations

None.

### Note on 2b, added 2026-12-27 after its result was known

The specification above is unchanged and the experiment ran as written. Afterwards a data check
(`results/forecast_vintage.json`) showed that the API's stored forecast is the last version, published
too late for scheduling. The question in 2b, how much of the saving survives with a forecast, is therefore
answered only for a forecast better than any that was available at decision time.

## 3. Stronger heuristics

Written 2026-12-27.

**What was already known.** All results of versions up to 0.3.0 and of section 1, so CP-SAT's gap to
greedy in every synthetic cell. No scheduler result on trace jobs had been seen; those runs were in
progress. The two heuristics had been run on small random test instances (unit tests) and timed on a
few instances of Experiment B, printing only seconds, moves and whether the cap was reached. **No gap
between CP-SAT and either heuristic had been computed on an Experiment B instance.**

- **Question.** How much of CP-SAT's advantage over greedy is left against heuristics that spend
  seconds instead of milliseconds?
- **Heuristics** (`src/scheduler/heuristics.py`), both planned on the same intensity as CP-SAT:
  - *Best-of-k*: greedy placement in 32 seeded random job orders and in greedy's own order; the best
    schedule counts. Instance `i` of a job count uses the same random numbers in every cell.
  - *Local search*: greedy's schedule, then jobs are re-placed alone or in pairs while that improves the
    plan, up to 200,000 tried moves. The cap was chosen from run time alone: about 14 seconds with 500
    jobs on the machine used, while the 250-job instances tried stopped by themselves.
  - *Best*: per instance, the complete schedule with the lowest carbon among greedy, best-of-k and local
    search. By construction the gap to it is never above the gap to greedy on the same instance.
- **Grid.** Every instance of Experiment B, synthetic and trace, winter and summer (four runs). CP-SAT
  is not run again: its recorded schedules are compared, including those stopped at the time limit.
- **Metrics.** Per cell and for each of greedy, best-of-k, local search and best: mean gap of CP-SAT
  with bootstrap 95 % CI over instances where both placed every job (10,000 resamples); crossover counts
  with at least 2 and at least 10 pairs; the sign-flip test of section 1 with Holm's correction, one
  family per run and comparator; instances where CP-SAT is worse; instances a heuristic could not
  complete; how often local search hit its cap; run times (median and 95th percentile).
- **Hypotheses.**
  1. In the three cells with high contention, loose slack and at least 100 jobs, CP-SAT stays ahead of
     the best heuristic after Holm's correction, in all four runs (twelve cells).
  2. In every run there are fewer crossover cells against the best heuristic than against greedy.
- **Success criterion.** CP-SAT's advantage *survives* stronger heuristics if all cells of hypothesis 1
  hold, *partly survives* if some do, and *does not survive* if none does. The paper's crossover counts
  are given against the best heuristic next to those against greedy, whatever the outcome.
- **Execution.** Starts after the runs of section 2 have ended, so that it does not disturb their solve
  times. Wall times depend on the machine and its load; schedules do not.

### Deviations

None.
