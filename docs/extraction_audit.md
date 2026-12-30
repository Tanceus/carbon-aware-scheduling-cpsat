# Extraction audit

This repository re-implements the scheduling core of a private, unpublished
codebase (the "source"). The source was read only; nothing in it was changed.
No source file was copied verbatim. The modules in `src/` were rewritten from
the behaviour described below, with the defects listed in section 5 fixed.

Scope of the audit: the CP-SAT solver, the greedy scheduler, the ILP variant,
the scheduling dispatcher, and every piece of code that computes a
"savings" or counterfactual (baseline) carbon figure.

## 1. Files and functions audited

| Source file | Public symbols | Inputs | Outputs |
|---|---|---|---|
| `src/scheduler/cp_sat_solver.py` | `CarbonAwareCPSAT(timeout_seconds=30.0, max_kw=10000.0)`, `.solve(jobs, carbon_profile, horizon_hours=48)`, `schedule_cp_sat(jobs, profile)` | list of `Job`; hourly CI list (gCO2/kWh); horizon in hours | `ScheduleResult` (scheduled jobs, unscheduled jobs, method label, total carbon, baseline carbon, savings %) |
| `src/scheduler/greedy.py` | `schedule_greedy(jobs, profile)`, `_finalize(scheduled, unscheduled, profile, method)` | list of `Job`; `CarbonProfile` | `ScheduleResult` |
| `src/scheduler/ilp.py` | `schedule_ilp(jobs, profile)` (PuLP) | list of `Job`; `CarbonProfile` | `ScheduleResult` |
| `src/scheduler/engine.py` | `schedule_jobs(jobs, method, horizon_hours, zone, actor, <account id>, audit)`, `load_sample_jobs(path)` | jobs or a sample JSON path; method name; zone | `ScheduleResult`; also writes an audit-log event and an embedding record |
| `src/models/job.py` | `Job`, `JobPriority`, `JobState`, `ScheduledJob`, `ScheduleResult` | dicts | dataclasses |
| `src/carbon/intensity.py` | `CarbonProfile`, `load_carbon_profile(...)` | zone, horizon | hourly CI list; falls back to a synthetic sinusoid when live data is missing |
| `src/agent/core.py` | `decide(job, meta, carbon)` (savings estimate only) | one job; current CI | action + "savings %" = (current CI - best window mean CI) / current CI |
| `src/arbitrage/engine.py` | `find_arbitrage`, `optimize_portfolio` (savings vs "run now in default zone") | job(s), zones | savings g and % (clamped at 0) |
| avoided-emissions module (excluded directory) | one engine class | two lists of `ScheduleResult` | avoided kg = max(0, baseline - scheduled) |
| reporting module (excluded directory) | one report builder | scheduled jobs with per-job average CI | avoided emissions vs an "ASAP" label |

There is **no standalone ASAP scheduler** in the source. "ASAP" appears only as
a label in the two excluded modules. The only computed counterfactual is the
slot-0 rule inside `_finalize` (section 4).

## 2. Imports of excluded modules

Excluded directories/modules (per the extraction rules): web API layer, auth,
persistence/DB and migrations, frontend, cloud adapters, third-party
integrations, deployment manifests, workers, avoided-emissions module, webhooks,
reporting/compliance, ML forecasting, other-region grid adapters, a third-party
commercial CI data adapter, container files, and all report-integrity code.

| In-scope file | Excluded imports (direct) | Transitive coupling |
|---|---|---|
| `cp_sat_solver.py` | none directly | `src.carbon.intensity` -> live data pipeline -> third-party CI adapter and other-region grid adapters; `src.models.job` carries an account-scoping id field |
| `greedy.py` | none directly | same as above via `src.carbon.intensity` and `src.models.job` |
| `ilp.py` | none directly (imports `pulp`) | same as above |
| `engine.py` | `src.ml.ensemble`, `src.ml.workload_embeddings` (ML), `src.compliance.audit` (reporting/compliance) | dispatcher also takes the account-scoping id and writes an audit event |
| `agent/core.py` | `src.cloud.registry`, `src.compliance.audit`, `src.agent.store` | live pipeline |
| `arbitrage/engine.py` | `src.cloud.registry`, `src.compliance.audit` | live pipeline |
| avoided-emissions module | `src.db.connection`, a crypto helper module | DB |
| reporting module | a crypto helper module | none |

Result for this repository: **zero** imports of any of the above. `src/` imports
only the standard library and `ortools`, except that `src/trace.py`, added in version 0.4.0,
also uses `numpy` and `pandas` (check with `grep -rhE "^(import|from)" src`).
The account-scoping id field had no role in any scheduling decision and was not
carried over (if ever needed, the agreed name is `stream_id`).

## 3. The source CP-SAT model, exactly as written

**Time resolution.** 1 hour per slot. Horizon `H = min(horizon_hours, len(CI))`,
default 48 slots.

**Release times.** None. Every job is available from slot 0.

**Candidate starts.** For job `j` with integer duration `d_j` (hours) and
deadline `D_j` (hours from slot 0):
`latest_j = min(D_j - d_j, H - d_j)`, candidates `t in {0, ..., latest_j}`.
If `latest_j < 0`: a `CRITICAL`-priority job gets `latest_j := 0` (it is placed
at slot 0 even though it cannot finish by its deadline); any other job is
dropped from the model without any status being reported.

**Pre-filter.** A job is kept if it is not `DEFERRABLE` or if
`min(D_j - d_j, H - d_j) >= 0`. If that leaves nothing, only `CRITICAL` jobs
are kept.

**Variables.** One Boolean `x[j,t]` per job and candidate start. No interval
variables.

**Constraints.**
1. Assignment: `sum_t x[j,t] = 1` for every job that has candidates.
2. Capacity: for every slot `tau in [0, H)`,
   `sum over (j,t) with t <= tau < t + d_j of x[j,t] <= 1`.
   This is a single machine with unit capacity: at most one job runs at a time.
   The constructor stores `max_kw` but no constraint uses it. There is no
   multi-resource capacity.
3. Precedence (`dep_job_id`): `x[j,t] = 0` whenever *some* candidate start `u`
   of the predecessor has `u + d_dep > t`. This is a static restriction (the
   successor may only start after the predecessor's *latest possible* end), not
   a conditional one. It is sound but over-constrained and can cut off the
   optimum.

**Objective.** Minimise `sum x[j,t] * c[j,t]` with
`c[j,t] = int( sum_{tau=t}^{t+d_j-1} CI[tau] * power_kw_j )`.
Units: gCO2/kWh x kW x 1 h = gCO2. The integer conversion is `int()`, i.e.
truncation toward zero at a scale factor of 1 (whole grams). It is not rounding
and it is not documented in the source.

**Reported carbon is a different quantity from the objective.** After solving,
the source reports `mean(CI window) * kwh_j * d_j`, i.e. it uses the `kwh`
field, not `power_kw`. The two fields default to each other when only one is
given, but can diverge, in which case the solver optimises one quantity and the
result reports another.

**Solver parameters.** Only `max_time_in_seconds = 30` (wall clock). Number of
workers left at the default (all cores, parallel portfolio, not deterministic).
No random seed. No deterministic time limit.

**Status handling.** `OPTIMAL` and `FEASIBLE` are treated identically, so a
time-limited feasible solution is reported the same way as a proven optimum.
`INFEASIBLE`, `UNKNOWN` and `MODEL_INVALID` silently fall back to the greedy
scheduler (method label `greedy_fallback`). If OR-Tools is not importable the
greedy result is returned with the label `greedy`. The profile start time is
`datetime.now()`, so outputs are not reproducible.

## 4. The source greedy scheduler and the savings rule

**Greedy.** Jobs sorted by `(deadline, -priority)`: earliest deadline first,
higher priority breaks ties. Single machine (a Boolean "occupied" array). For
each job, scan starts `0..latest_j`, skip any start that overlaps an occupied
slot, take the start with the lowest mean CI (strict `<`, so the earliest start
wins ties). If no start fits, the job goes to the unscheduled list. **The greedy
scheduler never places a job past its deadline.**

**Savings / counterfactual (`_finalize`).**
`baseline = sum over scheduled jobs of CI[0] * kwh_j * d_j` (or a hard-coded
450 gCO2/kWh when the profile is empty), and
`savings_pct = max(0, (baseline - total) / baseline * 100)`.
Problems with this counterfactual:
- every job is assumed to run at the slot-0 intensity, regardless of its own
  run window;
- the single-machine capacity is ignored (all jobs "run at slot 0" at once);
- unscheduled jobs are dropped from both sides of the comparison;
- negative savings are clamped to 0 and never reported.

The other savings figures in the source (agent, cross-zone, avoided-emissions,
reporting) all use a "run now" or slot-0 style counterfactual of the same kind
and are out of scope here.

**ILP variant.** Same time-indexed single-machine formulation as the CP-SAT
model (without priorities or precedence), solved with PuLP/CBC; objective uses
`mean CI * kwh * d`. It treats the PuLP status `Not Solved` as success. Not
extracted.

## 5. What this repository does instead

| Topic | Source | This repository |
|---|---|---|
| Time resolution | 1 h | `slot_minutes` per instance (30 for GB data) |
| Release times | none | `Job.release`, hard |
| Deadline | soft for `CRITICAL`, silent drop otherwise | hard for every job; infeasibility is a reported status |
| Capacity | single machine, unit | `AddCumulative` per named resource with integer demands |
| Objective scale | `int()` truncation, scale 1 | rounding at `COST_SCALE = 1000` (milligrams), documented in `src/scheduler/cpsat.py` |
| Objective vs reported metric | `power_kw` vs `kwh` | one quantity: `power_kw x slot hours x CI` |
| Solver params | wall-clock 30 s, all cores, no seed | `src/scheduler/params.py`: 1 worker, fixed seed, deterministic time limit |
| Status | FEASIBLE reported as if optimal; silent fallback | status string returned with every solve; no fallback (only the online simulator, added in 0.4.0, uses greedy's plan where a re-plan returns none, and counts it) |
| Counterfactual | slot-0 intensity, clamped at 0 | `src/baselines.py`: ASAP, random start, latest start; savings may be negative |
| Priorities, precedence | yes | not extracted (out of scope for this study) |

### Logic not extracted, and why

- **Job priorities** (`CRITICAL` deadline override, `DEFERRABLE` filter): the
  override is the deadline violation this study rules out.
- **Precedence (`dep_job_id`)**: the source encoding is over-constrained (see
  section 3). The study uses independent jobs.
- **ILP / PuLP variant**: duplicate of the CP-SAT formulation with a different
  solver.
- **Live CI loading and synthetic sinusoid fallback**: replaced by recorded GB
  data (`src/data.py`, `DATASETS.md`).
- **Every "savings" figure from the source**: replaced by `src/metrics.py`; no
  number from the source is reused.
