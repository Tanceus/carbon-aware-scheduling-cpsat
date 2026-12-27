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
