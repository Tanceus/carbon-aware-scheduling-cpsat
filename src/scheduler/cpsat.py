"""Exact carbon-minimising scheduler with OR-Tools CP-SAT.

Model (one instance)
--------------------
For every job ``j`` with release ``r_j``, duration ``d_j``, deadline ``D_j``:

* ``start_j``: integer variable with domain ``[r_j, D_j - d_j]``. The deadline
  is therefore hard: no value of ``start_j`` can finish late.
* ``x[j,s]``: one Boolean per candidate start ``s``, linked by
  ``start_j == s  <=>  x[j,s]`` (``AddMapDomain``) and ``ExactlyOne(x[j,.])``.
* ``interval_j``: fixed-size interval ``[start_j, start_j + d_j)``.

Every job must run, so each interval is always present. (An optional interval
with a free presence literal would let the minimiser drop jobs to save carbon.)
If no deadline-respecting assignment exists the solver proves it and the status
is ``INFEASIBLE``; nothing falls back to another method.

Constraints: for every resource ``k`` with capacity ``C_k``,
``AddCumulative({interval_j}, {demand_jk}, C_k)`` over jobs with
``demand_jk > 0``.

Redundant capacity rows (``params.time_indexed_capacity_rows``, on by
default): for every resource ``k`` and slot ``t``,
``sum over (j, s) with s <= t < s + d_j of demand_jk * x[j,s] <= C_k``,
added only for slots where the total possible demand exceeds ``C_k``. These
rows state the same capacity limit as the cumulative constraint, so the
feasible set and the optimum are unchanged; they give CP-SAT's LP relaxation
the classic time-indexed bound. On 100-job test instances this turned
time-limited FEASIBLE results into proven optima in seconds.

Capacity already taken by jobs outside the instance (``Instance.occupied``, online
scheduling only) enters as fixed intervals and lowers the right-hand side of the rows.

Objective: minimise ``sum_j sum_s x[j,s] * cost[j,s]`` where
``cost[j,s] = round(COST_SCALE * power_kw_j * slot_hours * sum(ci[s : s + d_j]))``,
i.e. integer milligrams of CO2 at ``COST_SCALE = 1000`` (see ``params.py``).
Per-job minimum costs are subtracted from the coefficients and added back as a
constant; this does not change the optimum.

Warm start (optional ``hint``): a complete schedule, one start per job inside
its window. Every start variable and every per-start Boolean is hinted (1 for
the hinted start, 0 otherwise), so the hint is complete. CP-SAT checks a
complete hint for feasibility before its search and, if it is feasible, reports
it as its first solution; since CP-SAT only reports improving solutions, the
returned incumbent's objective is then at most the hint's. ``SolveResult``
records the hint's objective (``hint_objective_scaled``) and the objective of
the first solution the solver reported (``first_solution_objective_scaled``),
so both facts can be checked per instance. Without a hint the model and the
solver call are exactly as before.
"""

from __future__ import annotations

import math
import time
from collections.abc import Mapping
from dataclasses import dataclass
from itertools import groupby

from ortools.sat.python import cp_model

from src.model import Instance, Schedule
from src.scheduler.params import COST_SCALE, DEFAULT_PARAMS, SolverParams

METHOD = "cpsat"
SOLUTION_STATUSES = ("OPTIMAL", "FEASIBLE")


@dataclass(frozen=True)
class SolveResult:
    schedule: Schedule
    status: str  # OPTIMAL | FEASIBLE | INFEASIBLE | UNKNOWN | MODEL_INVALID
    objective_scaled: int | None  # integer objective (mg CO2), None if no solution
    best_bound_scaled: float | None  # solver's lower bound on the objective
    objective_g: float | None  # carbon of the returned schedule on instance.ci, grams
    wall_time_s: float  # model build + solve, wall clock (not deterministic)
    solve_wall_time_s: float  # solver only, wall clock (not deterministic)
    deterministic_time: float  # solver work units (deterministic)
    params: Mapping[str, object]
    # Warm start only (None without a hint): integer objective of the hinted schedule,
    # and of the first solution the solver reported.
    hint_objective_scaled: int | None = None
    first_solution_objective_scaled: int | None = None

    @property
    def is_optimal(self) -> bool:
        return self.status == "OPTIMAL"

    @property
    def incumbent_le_hint(self) -> bool | None:
        """Incumbent objective <= hint objective (None without a hint or without a solution)."""
        if self.hint_objective_scaled is None or self.objective_scaled is None:
            return None
        return self.objective_scaled <= self.hint_objective_scaled


class _FirstSolution(cp_model.CpSolverSolutionCallback):
    """Records the objective of the first solution the solver reports."""

    def __init__(self) -> None:
        super().__init__()
        self.first: int | None = None

    def on_solution_callback(self) -> None:
        if self.first is None:
            self.first = int(round(self.objective_value))


def _check_hint(instance: Instance, hint: Mapping[str, int]) -> None:
    missing = [j.id for j in instance.jobs if j.id not in hint]
    outside = [j.id for j in instance.jobs if j.id in hint and not j.release <= hint[j.id] <= j.latest_start]
    if missing or outside or len(hint) != len(instance.jobs):
        raise ValueError(
            f"hint must give every job one start in its window (missing {missing}, outside {outside})"
        )


def cost_table(instance: Instance, scale: int = COST_SCALE) -> dict[str, list[int]]:
    """Integer cost of every candidate start: ``table[job_id][s - release]``."""
    table: dict[str, list[int]] = {}
    for job in instance.jobs:
        factor = scale * job.power_kw * instance.slot_hours
        table[job.id] = [
            round(factor * math.fsum(instance.ci[s : s + job.duration]))
            for s in range(job.release, job.latest_start + 1)
        ]
    return table


def scaled_cost(instance: Instance, starts: Mapping[str, int], scale: int = COST_SCALE) -> int:
    """Integer objective value (same rounding as the model) of any set of starts.

    Starts outside a job's window are scored with the same formula, so this can
    also score late ASAP placements.
    """
    total = 0
    for job_id, s in starts.items():
        job = instance.job_by_id[job_id]
        factor = scale * job.power_kw * instance.slot_hours
        total += round(factor * math.fsum(instance.ci[s : s + job.duration]))
    return total


def _add_capacity_rows(model, instance: Instance, name: str, cap: int, start_lits) -> None:
    rows: list[list[tuple[cp_model.IntVar, int]]] = [[] for _ in range(instance.horizon)]
    for job in instance.jobs:
        qty = job.resources.get(name, 0)
        if qty <= 0:
            continue
        for offset, lit in enumerate(start_lits[job.id]):
            s = job.release + offset
            for t in range(s, s + job.duration):
                rows[t].append((lit, qty))
    taken = instance.occupied.get(name, [0] * instance.horizon)
    for row, used in zip(rows, taken, strict=True):
        if row and sum(q for _, q in row) > cap - used:
            model.add(
                cp_model.LinearExpr.weighted_sum([v for v, _ in row], [q for _, q in row]) <= cap - used
            )


def _occupied_blocks(row) -> list[tuple[int, int, int]]:
    """(start, length, level) of the stretches of a row with a constant level above zero."""
    out, t = [], 0
    for level, group in groupby(row):
        n = len(list(group))
        if level:
            out.append((t, n, level))
        t += n
    return out


def solve(
    instance: Instance, params: SolverParams = DEFAULT_PARAMS, hint: Mapping[str, int] | None = None
) -> SolveResult:
    """Solve one instance. ``hint``: optional complete schedule (job id -> start) for a warm start."""
    t0 = time.perf_counter()
    if hint is not None:
        _check_hint(instance, hint)
    model = cp_model.CpModel()
    costs = cost_table(instance)

    start_vars: dict[str, cp_model.IntVar] = {}
    intervals: dict[str, cp_model.IntervalVar] = {}
    start_lits: dict[str, list[cp_model.IntVar]] = {}
    obj_lits: list[cp_model.IntVar] = []
    obj_coefs: list[int] = []
    offset = 0

    for idx, job in enumerate(instance.jobs):
        lo, hi = job.release, job.latest_start
        start = model.new_int_var(lo, hi, f"s{idx}")
        lits = [model.new_bool_var(f"x{idx}_{s}") for s in range(lo, hi + 1)]
        model.add_map_domain(start, lits, lo)
        model.add_exactly_one(lits)
        intervals[job.id] = model.new_fixed_size_interval_var(start, job.duration, f"i{idx}")
        start_vars[job.id] = start
        start_lits[job.id] = lits

        job_costs = costs[job.id]
        base = min(job_costs)
        offset += base
        for lit, c in zip(lits, job_costs, strict=True):
            if c != base:
                obj_lits.append(lit)
                obj_coefs.append(c - base)

    for name, cap in sorted(instance.capacity.items()):
        ivs, demands = [], []
        for job in instance.jobs:
            qty = job.resources.get(name, 0)
            if qty > 0:
                ivs.append(intervals[job.id])
                demands.append(qty)
        if ivs:
            for k, (t, length, level) in enumerate(_occupied_blocks(instance.occupied.get(name, ()))):
                ivs.append(model.new_fixed_size_interval_var(t, length, f"busy_{name}_{k}"))
                demands.append(level)
            model.add_cumulative(ivs, demands, cap)
        if params.time_indexed_capacity_rows:
            _add_capacity_rows(model, instance, name, cap, start_lits)

    model.minimize(cp_model.LinearExpr.weighted_sum(obj_lits, obj_coefs) + offset)

    hint_objective = None
    first = None
    if hint is not None:
        for job in instance.jobs:
            s_hint = hint[job.id]
            model.add_hint(start_vars[job.id], s_hint)
            for offset_s, lit in enumerate(start_lits[job.id]):
                model.add_hint(lit, 1 if job.release + offset_s == s_hint else 0)
        hint_objective = scaled_cost(instance, hint)
        first = _FirstSolution()

    solver = cp_model.CpSolver()
    params.apply(solver)
    status_code = solver.solve(model) if first is None else solver.solve(model, first)
    status = solver.status_name(status_code)

    if status in SOLUTION_STATUSES:
        starts = {job_id: int(solver.value(v)) for job_id, v in start_vars.items()}
        schedule = Schedule(METHOD, instance, starts, ())
        objective_scaled = int(round(solver.objective_value))
        recomputed = scaled_cost(instance, starts)
        if recomputed != objective_scaled:
            raise AssertionError(f"objective mismatch: solver {objective_scaled} vs recomputed {recomputed}")
        objective_g = math.fsum(instance.job_carbon_g(instance.job_by_id[i], s) for i, s in starts.items())
        bound = float(solver.best_objective_bound)
    else:
        schedule = Schedule(METHOD, instance, {}, tuple(j.id for j in instance.jobs))
        objective_scaled = None
        objective_g = None
        bound = None

    return SolveResult(
        schedule=schedule,
        status=status,
        objective_scaled=objective_scaled,
        best_bound_scaled=bound,
        objective_g=objective_g,
        wall_time_s=time.perf_counter() - t0,
        solve_wall_time_s=float(solver.wall_time),
        deterministic_time=float(solver.deterministic_time),
        params=params.as_dict(),
        hint_objective_scaled=hint_objective,
        first_solution_objective_scaled=None if first is None else first.first,
    )


def schedule(instance: Instance, params: SolverParams = DEFAULT_PARAMS) -> Schedule:
    return solve(instance, params).schedule
