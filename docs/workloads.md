# Workloads

Two kinds of jobs are used:

* **Synthetic jobs** (Experiments A to E, the first part of G, and A and C with issued
  forecasts), from the seeded generator in `src/jobs.py`. They are described first.
* **Trace jobs** (Experiments A and B on trace jobs, also A with issued forecasts, the
  online Experiment F and the second part of G), sampled from a real GPU cluster trace
  by `src/trace.py`. They are described in the last section.

**The synthetic workloads are not a real trace.** The distributions below are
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
realised contention can be below the target. At the high level with 4 jobs it is clearly below,
and some of these instances do not exceed capacity at all. The realised value is recorded
per instance in every results file.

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

## Trace jobs (Alibaba GPU cluster trace 2020)

Source: `cluster-trace-gpu-v2020`, machine-learning jobs submitted to a
production GPU cluster over about two months (see `DATASETS.md`).
`scripts/fetch_trace.py` downloads the job, task and instance tables with pinned
SHA-256 values, and `scripts/extract_trace.py` turns them into the job pool.

### What one trace job becomes

| Quantity | Mapping | Why |
|---|---|---|
| job | one row of the job table, all its tasks together | the tasks of a job run together, so they are placed together |
| release | first slot that begins at or after the job's `start_time`, in the trace's local time | `start_time` is the submission time: the maintainers compute waiting time as instance start minus this value |
| duration | earliest instance start to latest instance end, rounded **up** to 30-minute slots | leaves out the time the job waited in the cluster's queue |
| GPU demand | sum over tasks of `inst_num` x `plan_gpu`, in hundredths of a GPU | the request is what the cluster reserves |
| deadline | release + duration + floor(slack ratio x duration) | as for synthetic jobs; the trace has no deadlines |
| power | GPUs x uniform(0.3, 0.7) kW, rounded to 1 W | **assumed**, as for synthetic jobs; the trace has no power data |

CPU and memory requests are not used: capacity is GPUs only, as in Experiment B.

### Filters

Applied in this order. Counts come from `results/trace_workload.json`.

<!-- TRACE_FILTERS:BEGIN (generated by scripts/make_summary.py; do not edit) -->
| Step | jobs left | jobs removed | GPU hours left |
|---|---|---|---|
| all jobs in the job table | 1,055,501 | 0 |  |
| completed successfully (status Terminated) | 732,355 | 323,146 |  |
| requests a GPU | 714,903 | 17,452 |  |
| has a start and an end of its instances, not before submission | 714,895 | 8 | 4,484,208 |
| runs at least 1800 s | 237,350 | 477,545 | 4,341,071 |
| runs at most 172800 s | 236,373 | 977 | 3,753,916 |
| submitted on a day with at least 1000 such jobs | 235,912 | 461 | 3,724,775 |
<!-- TRACE_FILTERS:END -->

* **Completed only.** Failed jobs have no meaningful duration, and jobs still
  running when the trace ends have no end time.
* **GPU jobs only.** The capacity-limited resource is the GPU.
* **At least 30 minutes.** Shorter jobs do not fill one slot of the carbon data.
  They are most of the jobs but hold little of the GPU time.
* **At most 48 hours.** At slack 5 such a job may already wait ten days. The
  longest jobs are few but hold a visible share of the GPU time, which this filter
  removes.
* **Full days.** The first day of the trace is incomplete. A day must hold at least
  as many usable jobs as the largest instance planned.

### Instances

One instance is `n` jobs drawn without replacement from one random day of the
pool, so arrivals follow the real time of day. The trace hides its dates but keeps
the time of day and the weekday (UTC+8). The instance therefore starts at a random
midnight of the carbon data on the same weekday, with 00:00 local trace time placed
at 00:00 UTC. In summer this is one hour off British local time.

Contention, slack, capacity and the carbon horizon are defined as for synthetic
jobs. A few trace jobs are very large, and capacity is never below the largest job,
so small instances stay below the contention target of 1.3; the realised value is
recorded per instance.

### Known limits of the mapping

* The model holds a job's whole GPU request for its whole run. In the trace some
  instances of a job end earlier, so GPU time is overstated; the ratio is recorded in
  the results file, as is the effect of rounding durations up.
* The jobs ran in China in 2020 and are placed on the British grid of 2025 and 2026,
  or of 2023 and 2024 where issued forecasts are used.
* Whether a job could have waited is unknown. The slack is an assumption.
