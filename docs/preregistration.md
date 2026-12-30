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

None in the analysis. Correction to the description above, added 2026-12-29: the cold and the warm run of
Experiment D ran at the same time, so up to 16 solves, not 8, ran at once. Wall time stays an upper bound on
the solver's CPU-seconds.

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

- Execution only: the summer run of 2a was interrupted several times (memory, a restart) and continued
  from its saved instances with 1 to 8 workers. The schedules do not depend on the number of workers;
  the wall times of that run do and are not comparable between cells.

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

## 4. Forecasts as they were issued

Written 2026-12-27.

**What was already known.** All results of Experiments A and C (windows winter and summer) and of
section 2b, and the data check `results/forecast_vintage.json`: the stored forecast is the last version,
and its error is far below that of the forecasts available at decision time. The check covers the two
2023 windows used here. For these windows the following had also been looked at: how many slots have an
archived forecast, how far ahead it reaches, and how late measured values appear. **No schedule had been
computed on the 2023 windows, so no savings were known for them.**

- **Questions.** (a) How much do the savings of Experiment A shrink when schedulers plan with the forecast
  that existed at decision time, instead of the API's stored one? (b) The same for the persistence rows:
  they use the intensity 24 hours before *each* slot, but all jobs are planned at slot 0, so for slots
  more than a day ahead they use values from after the decision.
- **Windows.** `summer_2023` and `winter_2023`, the periods with an archive of issued forecasts. The
  windows of Experiment A cannot be used: the archive has none for winter 2025-26.
- **Information modes.** All schedules are planned once, at slot 0, and scored on actual intensity.
  - *oracle*, *forecast* (stored) and *persistence*: as in Experiment A.
  - *issued*: the newest archived forecast that surely existed at slot 0 (`src/issued.py`; at most 6 slots
    old), up to its first missing slot. It must cover at least 48 slots; after its end the last 48 values
    repeat daily.
  - *last_day*: for each slot, the measured value at the same time of day on the newest earlier day for
    which one was visible at slot 0, as it was shown then. Later revisions are not used.
  - Start slots where one of the five modes is not available (for *last_day*: a time of day not measured
    in the last 7 days) are not drawn.
- **Grid.** Three parts, each with 30 instances per cell and window, 25 jobs, contention 0.9, and CP-SAT,
  greedy and the two Wiesner-style strategies as in Experiment A:
  - *A, synthetic jobs*: slack 0, 0.25, 0.5, 1, 2, 3 and 5.
  - *A, trace jobs*: slack 5.
  - *C*: the instances of the first part at slack 1; CP-SAT against the three counterfactuals.
- **Metrics.** Savings against ASAP on actual intensity, mean with bootstrap 95 % CI (10,000 resamples).
  Per cell also the mean *paired* difference in savings, in percentage points, between two modes on the
  same instances with its bootstrap 95 % CI: forecast - issued, oracle - issued, issued - last_day,
  persistence - last_day. For C, the savings against each counterfactual and the range of the means.
- **Hypotheses**, for CP-SAT at slack 5 in the four cases (two windows, synthetic and trace jobs):
  1. forecast - issued has a CI above zero.
  2. The savings with the issued forecast have a CI above zero.
  3. The mean savings with the issued forecast are at least those of *last_day*.

  No direction is predicted for the other slack values, the other methods, persistence - last_day, or C.
- **Success criterion.** Each hypothesis is reported per case as met or not met. The earlier forecast rows
  are called *optimistic* if hypothesis 1 holds in all four cases, *partly optimistic* if in some, and
  *not shown to be optimistic* if in none.
- **Consequence for the text.** Whatever the outcome, the paper and the README report the issued forecast
  as the realistic case, and label the stored forecast and persistence rows of Experiments A and C as
  using information from after the decision.
- **Execution.** Estimated below one hour in total. It runs next to the last run of section 2, at idle
  priority; solve times are not reported from it.

### Deviations

None in the runs. Note added 2026-12-29: `results/forecast_vintage.json`, the data check this section starts
from, was written before its script was committed; it recorded a changed working tree and a code fingerprint
that matches no commit. It was written again on that day from committed code, with the same values.

## 5. Online rolling horizon (Experiment F)

Written 2026-12-27.

**What was already known.** All synthetic results, the error of issued forecasts by lead time, and the
finding that all jobs of Experiments A to E are known in advance. The runs of sections 2a, 3 and 4 were
unfinished or not started; no result of theirs had been seen. The simulator had been run on small random
test instances (unit tests) and timed on instances outside the grid (numbers 1000 and 1001), printing
only seconds, numbers of re-plans and solver status. To check the script, it was also run on 16 instances
with 5 jobs, a size outside the grid; the resulting table was looked at with every digit hidden, so
that only signs and layout were visible. **No savings, gap or regret of an online policy had been
computed on an instance of the grid.**

- **Question.** Is exact scheduling still worth it when jobs arrive over time and the scheduler plans
  with the forecast it really has?
- **Setting** (`src/online.py`, `experiments/exp_online.py`). The jobs of one trace day arrive at their
  submission times. In every 30-minute slot with waiting jobs, the policy plans all jobs that have
  arrived and not started, with the newest forecast issued by then (as in section 4: after its end, its
  last day repeats). Jobs planned for the current slot start and stay fixed. Where no forecast at most 6
  slots old exists, the last usable one stays in use. The policy never sees later jobs, later
  forecasts, or any actual intensity.
- **Policies.**
  - *greedy-online*: the greedy rule of the other experiments, applied again in every slot.
  - *best-heuristic-online*: the plan with the lowest carbon on the forecast among greedy, best-of-k and
    local search, with the settings of section 3.
  - *CP-SAT-online*: CP-SAT with a deterministic limit of 1.0 per re-plan, warm-started with its previous
    plan. Where it returns no schedule, greedy's plan is used and the re-plan is counted as a fallback.
  - The same rule for all: jobs that the policy cannot place, or whose latest start has passed, take the
    earliest slots the plan leaves free. A job that finishes after its deadline is a miss.
- **Reference points.** *Run immediately* (ASAP) and the *offline oracle*: CP-SAT with all jobs and the
  actual intensity known at slot 0, deterministic limit 30, warm-started with greedy's schedule.
- **Grid.** Trace jobs; 25, 100 and 250 per instance; contention 0.9 and 1.3; slack 1 and 3; windows
  `summer_2023` and `winter_2023`; 30 instances per cell: 24 cells, 720 instances. Instance `i` of a job
  count has the same jobs in every cell and window, and the same start in every cell of a window.
- **Metrics**, on actual intensity, per cell, means with bootstrap 95 % CI (10,000 resamples):
  savings against run-immediately; gap of CP-SAT-online to best-heuristic-online and to greedy-online,
  `(heuristic - cpsat) / heuristic`; regret, `(policy - oracle) / oracle`, where the oracle has a
  schedule. The gap to best-heuristic-online is also given for instances in which neither policy missed
  a deadline. Sign-flip test of section 1 on that gap (all instances), Holm-corrected, one family of 12
  cells per window. Deadline misses (jobs and instances) of every policy, of ASAP, and the number of
  instances for which the oracle proves that no schedule meets every deadline. Re-plan time: median, 95th
  percentile, maximum. Solver status and fallbacks.
- **Hypotheses.**
  1. CP-SAT-online saves carbon against run-immediately: CI above zero in all 24 cells.
  2. CP-SAT-online beats best-heuristic-online after Holm's correction in the four cells with high
     contention, loose slack and at least 100 jobs (two job counts, two windows).
  3. It does so in fewer than half of the 24 cells.
- **Success criterion.** Exact re-planning *pays off online* if all four cells of hypothesis 2 hold, *in
  part* if some do, and *does not* if none does. Deadline misses are reported next to every savings
  figure; a policy with more misses than another is not called better on carbon alone.
- **Execution.** Detached, each finished instance saved at once. In the timing probe (contention 1.3,
  slack 3, busy machine) one instance with 250 jobs took about 300 s for the oracle and 66 s for
  CP-SAT-online; both heuristics took under 2 s. If all 240 instances with 250 jobs took that long, four
  workers would need about 6 hours. Wall times depend on the machine and its load; starts and carbon do
  not.

### Deviations

None in the runs. Correction to *What was already known*, added 2026-12-29: of section 2a, the winter run had
finished on 2026-12-27 at 12:49 UTC, before this section was committed at 18:44 UTC; only its summer run was
unfinished. What is said there about not having seen results applies to both.
Also missing there: section 2b (Experiment A on trace jobs) had finished on 2026-12-27 at 07:58 UTC and its
results were known, as section 4 says. It involves no online policy and no issued forecast.

## 6. Scaling (Experiment G)

Written 2026-12-27.

**What was already known.** Experiment B's solve times, status and gaps for up to 500 synthetic jobs. Its
trace counterpart (section 2a) was unfinished and had not been looked at. No instance with more than 500
jobs had been solved. After this section was written and before it was committed, a smoke test of the
script solved instances 0 and 1 with 25 and 50 jobs of both job types; those with 50 jobs belong to the
grid. Their results were not looked at, and they are solved again in the run.

- **Question.** How do CP-SAT's time and the quality of its result change with the number of jobs?
- **Grid.** 50, 100, 250, 500 and 1000 jobs; contention 1.3 and slack 3, where Experiment B found the
  largest gaps and the longest solves; synthetic and trace jobs; winter; 30 instances per cell. New
  instances, not those of Experiment B. CP-SAT with the usual settings: one worker, deterministic limit 30,
  no warm start.
- **Metrics.** Per job count and job type: wall time of CP-SAT and of greedy (median, 95th percentile);
  status counts, with solves that return no schedule shown as such; gap to the proven bound, `(incumbent -
  bound) / incumbent` (median, maximum); mean gap to greedy with bootstrap 95 % CI, and its number of pairs.
- **Hypotheses.** (i) The median wall time grows with every step in the job count, for both job types.
  (ii) At 1000 synthetic jobs most solves stop at the limit without a proof.
- **Success criterion.** Descriptive; both hypotheses are reported as met or not met.
- **Execution.** At most 4 solves at a time, so that times are less affected by each other; the number used
  is recorded. Wall times depend on the machine, everything else does not.

### Deviations

- Execution only: the run with trace jobs was interrupted once and continued from its saved instances, with
  the same 4 workers.
- Correction to *What was already known*, added 2026-12-29: of section 2a only the summer run was unfinished;
  the winter run had finished (see section 5). What is said there about not having looked applies to both.
