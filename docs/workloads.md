# Synthetic workloads

**The workloads are synthetic, not a real trace.** Every job in every experiment
comes from the seeded generator in `src/jobs.py`. The distributions below are
round-number modelling assumptions chosen to give a mix of short and long,
small and large jobs. They are not calibrated to any production system, and
results should be read as "under these workload assumptions".

## Time

One slot = 30 minutes, matching the half-hourly GB carbon-intensity data.
All job times are integer slots counted from the start of the instance.

## Per-job distributions (defaults in `WorkloadSpec`)

| Quantity | Distribution | Range |
|---|---|---|
| duration | uniform integer | 1 to 16 slots (0.5 h to 8 h) |
| release | uniform integer | slot 0 to 47 (first 24 h of the instance) |
| resource demand (`gpu`) | categorical | 1, 2, 4, 8 units with probabilities 0.4, 0.3, 0.2, 0.1 |
| power draw | demand x uniform(0.3, 0.7) kW per unit, rounded to 0.01 kW | 0.3 to 5.6 kW |
| slack | fixed per instance: `floor(slack_ratio x duration)` slots | see below |
| deadline | `release + duration + slack` | |

Power is constant while a job runs. Jobs are independent (no precedence),
non-preemptive and have a fixed duration.

## Experiment knobs

**Slack ratio** = `(deadline - release - duration) / duration`. It is set
exactly by construction (rounded down to whole slots), the same ratio for every
job in an instance. Ratio 0 means the job must start at its release.

**Contention** = peak per-slot demand if every job started at its release with
no capacity limit, divided by capacity. Capacity is set to
`ceil(peak / contention)`, and never below the largest single-job demand (so
every job fits on its own). Because of the rounding and that floor, the
realised contention can be slightly below the target, especially at 4 jobs; the
realised value is recorded per instance in every results file.

With contention <= 1 the all-at-release schedule fits, so a deadline-respecting
schedule always exists. With contention > 1 some instances have no
deadline-respecting schedule at all; CP-SAT then returns `INFEASIBLE` and that
count is reported per cell.

**CI horizon** = latest deadline + 48 slots of tail (24 h), so the ASAP
reference can run late without leaving the data. The tail never affects CP-SAT
or greedy, which cannot start a job after its latest start.

## Randomness

* Every draw uses `random.Random(seed).random()` only (the one stdlib method
  whose sequence Python guarantees across versions); integers, weighted
  choices and shuffles are built from it in `src/seeds.py`.
* Seeds are derived with SHA-256 from the base seed in
  `experiments/config.yaml` and the experiment keys, so they are stable across
  machines and runs.
* Experiment B uses common random numbers: instance *i* of a given job count
  has the same jobs and the same CI start slot in every contention and slack
  cell. Only deadlines (slack) and capacity (contention) change between cells.
* Experiment A does the same per window: instance *i* has the same jobs and CI
  start slot at every slack level and in every CI information mode; only
  deadlines (slack) and the CI the schedulers see (mode) change. Start slots
  are drawn only where the oracle, forecast and persistence series are all
  valid for the whole horizon.
* Experiment C reuses Experiment A's instances at slack 1.0 unchanged; each
  random-start baseline draw has its own derived seed.

## Experiment D: job mix with two resources (`MixSpec`)

Experiment D replaces the single job type with three job classes and adds
power as a second capacity-limited resource. **The classes and every range
below are assumed round numbers**, chosen so that long, GPU-heavy training
jobs, mid-sized batch jobs and short CPU-only ETL jobs share one cluster. They
are not calibrated to a trace or to a specific accelerator.

| Class | Share of jobs | Duration | GPUs per job | Power draw |
|---|---|---|---|---|
| training | 0.2 | 8 to 32 slots (4 h to 16 h) | 4 or 8 (probability 0.6, 0.4) | host 0.30-0.60 kW + 0.30-0.40 kW per GPU |
| batch | 0.5 | 2 to 8 slots (1 h to 4 h) | 1 or 2 (probability 0.6, 0.4) | host 0.10-0.30 kW + 0.20-0.35 kW per GPU |
| ETL | 0.3 | 1 to 4 slots (0.5 h to 2 h) | 0 (CPU only) | host 0.10-0.30 kW |

All ranges are uniform. Power is rounded to 0.01 kW. Releases are uniform
over the first 24 h, and slack is set as above.

**Two resources.** Every job demands `gpu` (an integer count, 0 for ETL) and
`power_w` (its power draw in whole watts). The target contention sets the
capacity of **each** resource the same way as before: `ceil(peak / contention)`
of that resource's all-at-release peak, never below the largest single-job
demand. CP-SAT enforces both with one `AddCumulative` each (plus the redundant
time-indexed rows); greedy and ASAP check both before placing a job.

Job ids are `j<i>.<class>`, so results can be broken down by class.
