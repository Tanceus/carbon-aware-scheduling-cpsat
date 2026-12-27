"""Experiments B and D: where does CP-SAT beat greedy? (the crossover map)

One command per run:
    python experiments/exp_crossover.py [--section exp_b|exp_d|exp_b_trace] [--window W] [--workers K]

Sections (experiments/config.yaml):
* ``exp_b``: single resource (GPU count), default synthetic workload; run on
  every window in ``exp_b.windows`` (winter is primary; summer is the
  robustness rerun with the same jobs).
* ``exp_d``: scale and two resources: training / batch / ETL job mix with
  GPU-count and power (watts) capacity, both enforced by ``AddCumulative``.
* ``exp_b_trace``: the ``exp_b`` grid with jobs sampled from the Alibaba GPU
  cluster trace (src/trace.py) instead of synthetic ones. Slot 0 is midnight,
  on the weekday of the sampled trace day.
* ``exp_scaling``, ``exp_scaling_trace``: one contention and slack level, more job
  counts, for solve time and gap against size; one figure for both.

Writes ``results/<output>[_<window>].json`` and the section's figures
(``<figure_prefix>[_<window>]_gap_heatmap.pdf`` and ``..._runtime.pdf``); the
window suffix is left out for the section's first window.

Design (all settings in experiments/config.yaml):
* CI: oracle (the API ``actual`` field) for scheduling and for scoring.
* Grid: jobs x contention x slack; N seeded instances per cell.
* Common random numbers: instance i of a given job count uses the same jobs
  and the same CI start offset (an index into the window's valid starts) in
  every contention/slack cell and in every window; only deadlines (slack),
  capacity (contention) and the CI trace (window) change.
* Methods: CP-SAT, greedy, ASAP, and the two Wiesner-style strategies
  (src/scheduler/wiesner.py), which ignore capacity as in their paper; their
  capacity violations are counted.
* gap% = (greedy - cpsat) / greedy * 100 per instance, on instances where both
  placed every job; mean with a percentile bootstrap 95% CI. Crossover cell =
  CI lower bound > 0, reported for each ``crossover_min_paired`` threshold.
* Long limit: in every cell with ``long_limit.jobs`` jobs where more than
  ``feasible_share_above`` of the CP-SAT solves stopped FEASIBLE at the
  configured limit, the first ``long_limit.n_instances`` instances are solved
  again with ``long_limit.max_deterministic_time``; the JSON reports how the
  status and the gap to greedy change.
* Nothing is dropped: every instance, including time-limited and infeasible
  ones, is in the JSON with its CP-SAT status.
* Per-instance results are appended to results/tmp/<output>_partial.jsonl so an
  interrupted run resumes where it stopped (only if the code fingerprint matches).
* Warm start (``--warm-start``): CP-SAT gets greedy's schedule as a complete
  hint whenever greedy placed every job (cpsat.py, ``hint``); everything else
  (instances, seeds, limits, long-limit rule) is unchanged. Output and figures
  get the suffix ``_warm``. Each hinted solve records the hint's objective, the
  first solution's objective, and whether the incumbent is at most the hint.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from dataclasses import replace
from multiprocessing import Pool
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import common  # noqa: E402

from src import jobs as J  # noqa: E402
from src import metrics as M  # noqa: E402
from src import seeds  # noqa: E402
from src import trace as T  # noqa: E402
from src.scheduler import asap, cpsat, greedy, wiesner  # noqa: E402
from src.scheduler.params import SolverParams  # noqa: E402

WIESNER = ("wiesner_ni", "wiesner_int")
SCALING = ("exp_scaling", "exp_scaling_trace")
_STATE: dict = {}


WARM_SUFFIX = "_warm"


def output_name(sec: dict, window: str, warm: bool = False) -> str:
    """File stem for a section and window: no suffix for the section's first window."""
    stem = sec["output"] if window == sec["windows"][0] else f"{sec['output']}_{window}"
    return stem + (WARM_SUFFIX if warm else "")


def figure_prefix(sec: dict, window: str, warm: bool = False) -> str:
    prefix = sec["figure_prefix"] if window == sec["windows"][0] else f"{sec['figure_prefix']}_{window}"
    return prefix + (WARM_SUFFIX if warm else "")


def _init_worker(cfg: dict, section: str, window: str, warm: bool = False) -> None:
    _STATE["cfg"] = cfg
    _STATE["section"] = section
    _STATE["series"] = common.load_window(cfg, window)
    _STATE["params"] = SolverParams.from_config(cfg["solver"])
    _STATE["warm"] = warm


def greedy_hint(g_sched) -> dict[str, int] | None:
    """Warm-start hint: greedy's starts, only when greedy placed every job."""
    return dict(g_sched.starts) if g_sched.is_complete else None


def task_key(t: tuple) -> str:
    n, c_label, _, s_label, _, i = t[:6]
    return f"{n}|{c_label}|{s_label}|{i}"


def make_jobs(sec: dict, n: int, slack: float, seed: int):
    if sec.get("workload", "default") == "trace":
        return T.sample_jobs(common.trace_pool(), T.TraceSpec(n_jobs=n, slack_ratio=slack), seed)[0]
    if sec.get("workload", "default") == "mix":
        return J.generate_mix(J.MixSpec(n_jobs=n, slack_ratio=slack), seed)
    return J.generate_jobs(J.WorkloadSpec(n_jobs=n, slack_ratio=slack), seed)


def start_candidates(sec: dict, series, h_max: int, n: int, jobs_seed: int) -> list[int]:
    """Start slots an instance may use: any valid one, or for trace jobs only midnights
    of the sampled trace day's weekday."""
    ok = series.valid_starts(h_max, (sec["ci_mode"], "oracle"))
    if sec.get("workload", "default") != "trace":
        return ok
    _, day = T.sample_jobs(common.trace_pool(), T.TraceSpec(n_jobs=n, slack_ratio=0), jobs_seed)
    return T.aligned_starts(ok, series.slot_time, day)


def workload_defaults(sec: dict) -> dict:
    if sec.get("workload", "default") == "trace":
        return T.TraceSpec(n_jobs=0, slack_ratio=0).as_dict()
    if sec.get("workload", "default") == "mix":
        return J.MixSpec(n_jobs=0, slack_ratio=0).as_dict()
    return J.WorkloadSpec(n_jobs=0, slack_ratio=0).as_dict()


def build_instance(cfg: dict, section: str, series, n: int, c_val: float, s_val: float, i: int):
    """Instance, actual CI slice and metadata for instance i of a cell."""
    sec = cfg[section]
    base = cfg["seeds"]["base"]
    jobs_seed = seeds.derive_seed(base, section, "jobs", n, i)
    offset_seed = seeds.derive_seed(base, section, "offset", n, i)
    # Offset is drawn so that the longest horizon (loosest slack) fits; shared by all cells.
    h_max = max(
        J.required_horizon(make_jobs(sec, n, s, jobs_seed), sec["tail_slots"]) for s in sec["slack"].values()
    )
    starts_ok = start_candidates(sec, series, h_max, n, jobs_seed)
    offset = starts_ok[seeds.rand_int(seeds.rng(offset_seed), 0, len(starts_ok) - 1)]

    job_set = make_jobs(sec, n, s_val, jobs_seed)
    horizon = J.required_horizon(job_set, sec["tail_slots"])
    ci_sched = series.ci(sec["ci_mode"])[offset : offset + horizon]
    ci_actual = series.actual[offset : offset + horizon]
    inst = J.build_instance(job_set, ci_sched, c_val, cfg["data"]["slot_minutes"])
    meta = {
        "jobs_seed": jobs_seed,
        "offset_slot": offset,
        "start_utc": series.slot_time(offset).strftime("%Y-%m-%dT%H:%MZ"),
        "horizon": horizon,
        "capacity": inst.capacity["gpu"],
        "realised_contention": J.realised_contention(job_set, inst.capacity)["gpu"],
    }
    if len(inst.capacity) > 1:
        meta["capacity_all"] = dict(sorted(inst.capacity.items()))
        meta["realised_contention_all"] = dict(sorted(J.realised_contention(job_set, inst.capacity).items()))
    return inst, ci_actual, meta


def _cpsat_record(res, ci_actual) -> dict:
    c_sched = res.schedule
    rec = {
        "status": res.status,
        "wall_s": res.wall_time_s,
        "solve_wall_s": res.solve_wall_time_s,
        "det_time": res.deterministic_time,
        "objective_scaled": res.objective_scaled,
        "bound_scaled": res.best_bound_scaled,
        "unscheduled": M.infeasible_count(c_sched),
        "late": M.deadline_violations(c_sched),
        "capacity_violations": M.capacity_violations(c_sched),
        "carbon_g": M.carbon_g(c_sched, ci_actual) if c_sched.is_complete else None,
    }
    if res.hint_objective_scaled is not None:  # warm start only; cold records are unchanged
        rec["hint_objective_scaled"] = res.hint_objective_scaled
        rec["first_solution_objective_scaled"] = res.first_solution_objective_scaled
        rec["incumbent_le_hint"] = res.incumbent_le_hint
    return rec


def run_instance(task: tuple) -> dict:
    n, c_label, c_val, s_label, s_val, i = task
    cfg, section, series, params = _STATE["cfg"], _STATE["section"], _STATE["series"], _STATE["params"]
    inst, ci_actual, meta = build_instance(cfg, section, series, n, c_val, s_val, i)

    rec = {
        "key": task_key(task),
        "n_jobs": n,
        "contention": c_label,
        "slack": s_label,
        "i": i,
        **meta,
    }

    for name, fn in (("greedy", greedy.schedule), ("asap", asap.schedule)):
        t0 = time.perf_counter()
        sched = fn(inst)
        rec[name] = {
            "wall_s": time.perf_counter() - t0,
            "unscheduled": M.infeasible_count(sched),
            "late": M.deadline_violations(sched),
            "capacity_violations": M.capacity_violations(sched),
            "carbon_g": M.carbon_g(sched, ci_actual),
        }
        if name == "greedy":
            g_sched = sched

    hint = greedy_hint(g_sched) if _STATE.get("warm") else None
    res = cpsat.solve(inst, params) if hint is None else cpsat.solve(inst, params, hint=hint)
    rec["cpsat"] = _cpsat_record(res, ci_actual)
    if g_sched.is_complete and res.schedule.is_complete:
        g, c = rec["greedy"]["carbon_g"], rec["cpsat"]["carbon_g"]
        rec["gap_pct"] = (g - c) / g * 100.0
    else:
        rec["gap_pct"] = None

    ni = wiesner.non_interrupting(inst)
    rec["wiesner_ni"] = {
        "carbon_g": M.carbon_g(ni, ci_actual),
        "capacity_violations": M.capacity_violations(ni),
    }
    it = wiesner.interrupting(inst)
    rec["wiesner_int"] = {
        "carbon_g": it.carbon_g(ci_actual),
        "capacity_violations": it.capacity_violations(),
        "interruptions": it.interruptions(),
    }
    return rec


def run_long(task: tuple) -> dict:
    """CP-SAT only, with a longer deterministic time limit (task[6])."""
    n, c_label, c_val, s_label, s_val, i, det_limit = task
    cfg, section, series = _STATE["cfg"], _STATE["section"], _STATE["series"]
    params = replace(_STATE["params"], max_deterministic_time=float(det_limit))
    inst, ci_actual, _ = build_instance(cfg, section, series, n, c_val, s_val, i)
    hint = greedy_hint(greedy.schedule(inst)) if _STATE.get("warm") else None
    res = cpsat.solve(inst, params) if hint is None else cpsat.solve(inst, params, hint=hint)
    return {"key": task_key(task), "cpsat": _cpsat_record(res, ci_actual)}


def _status_counts(recs: list[dict]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for r in recs:
        counts[r["cpsat"]["status"]] = counts.get(r["cpsat"]["status"], 0) + 1
    return dict(sorted(counts.items()))


def cell_summary(
    cell_recs: list[dict], boot_seed: int, resamples: int, min_paired: tuple[int, ...] = (2,)
) -> dict:
    gaps = [r["gap_pct"] for r in cell_recs if r["gap_pct"] is not None]
    status_counts = _status_counts(cell_recs)

    def method(name: str) -> dict:
        rs = [r[name] for r in cell_recs]
        complete = [x for x in rs if x["unscheduled"] == 0 and x["carbon_g"] is not None]
        return {
            "n_complete": len(complete),
            "mean_carbon_kg_complete": (
                common.mean(x["carbon_g"] for x in complete) / 1000 if complete else None
            ),
            "instances_with_unscheduled": sum(1 for x in rs if x["unscheduled"] > 0),
            "unscheduled_jobs_total": sum(x["unscheduled"] for x in rs),
            "late_jobs_total": sum(x["late"] for x in rs),
            "instances_with_late": sum(1 for x in rs if x["late"] > 0),
            "capacity_violations_total": sum(x["capacity_violations"] for x in rs),
        }

    paired = [r for r in cell_recs if r["gap_pct"] is not None]
    gap = common.bootstrap_mean_ci(gaps, boot_seed, resamples)
    cp = [r["cpsat"] for r in cell_recs]
    ci_above_zero = gap["lo"] is not None and gap["lo"] > 0
    greedy_fail_cpsat_ok = sum(
        1 for r in cell_recs if r["greedy"]["unscheduled"] > 0 and r["cpsat"]["unscheduled"] == 0
    )
    hinted = [x for x in cp if x.get("hint_objective_scaled") is not None]
    warm = (
        {
            "warm_start": {
                "hinted": len(hinted),
                "with_solution": sum(1 for x in hinted if x["objective_scaled"] is not None),
                "first_solution_is_hint": sum(
                    1 for x in hinted if x["first_solution_objective_scaled"] == x["hint_objective_scaled"]
                ),
                "incumbent_le_hint": sum(1 for x in hinted if x["incumbent_le_hint"]),
                "incumbent_below_hint": sum(
                    1
                    for x in hinted
                    if x["objective_scaled"] is not None
                    and x["objective_scaled"] < x["hint_objective_scaled"]
                ),
            }
        }
        if hinted
        else {}
    )
    return {
        "n_instances": len(cell_recs),
        "realised_contention_mean": common.mean(r["realised_contention"] for r in cell_recs),
        "cpsat_status_counts": status_counts,
        # Status of the CP-SAT solves behind the gap: a FEASIBLE (time-limited) incumbent
        # makes that instance's gap a lower bound on the optimal-vs-greedy gap.
        "paired_cpsat_status_counts": _status_counts(paired),
        "methods": {m: method(m) for m in ("cpsat", "greedy", "asap")},
        "paired_mean_carbon_kg": {
            "cpsat": common.mean(r["cpsat"]["carbon_g"] for r in paired) / 1000 if paired else None,
            "greedy": common.mean(r["greedy"]["carbon_g"] for r in paired) / 1000 if paired else None,
        },
        "gap_pct": {**gap, "min": min(gaps) if gaps else None, "max": max(gaps) if gaps else None},
        "crossover": bool(ci_above_zero),
        "crossover_by_min_paired": {str(k): bool(ci_above_zero and gap["n"] >= k) for k in min_paired},
        "greedy_incomplete_but_cpsat_found_schedule": greedy_fail_cpsat_ok,
        "greedy_incomplete_but_cpsat_found_schedule_pct": greedy_fail_cpsat_ok / len(cell_recs) * 100.0,
        "proven_infeasible": status_counts.get("INFEASIBLE", 0),
        "cpsat_det_time": common.quantiles([x["det_time"] for x in cp]),
        "cpsat_wall_s": common.quantiles([x["wall_s"] for x in cp]),
        "greedy_wall_s": common.quantiles([r["greedy"]["wall_s"] for r in cell_recs]),
        **warm,
    }


def wiesner_summary(cell_recs: list[dict], seed_for, resamples: int) -> dict:
    """Per Wiesner strategy: capacity violations, and carbon relative to CP-SAT
    ((method - cpsat) / cpsat * 100) on instances where CP-SAT placed every job.
    Negative values mean less carbon than CP-SAT, which these capacity-unaware
    strategies can only reach by exceeding capacity or (interrupting) by
    splitting jobs."""
    out = {}
    for name in WIESNER:
        if not cell_recs or name not in cell_recs[0]:
            continue
        base = [r for r in cell_recs if r["cpsat"]["carbon_g"] is not None]
        rel = [(r[name]["carbon_g"] - r["cpsat"]["carbon_g"]) / r["cpsat"]["carbon_g"] * 100.0 for r in base]
        viol = sum(1 for r in cell_recs if r[name]["capacity_violations"] > 0)
        feasible_equal = sum(
            1
            for r in base
            if r[name]["capacity_violations"] == 0 and r[name]["carbon_g"] <= r["cpsat"]["carbon_g"] + 1e-6
        )
        out[name] = {
            "instances_with_capacity_violation": viol,
            "capacity_violation_pct": viol / len(cell_recs) * 100.0,
            "carbon_vs_cpsat_pct": common.bootstrap_mean_ci(rel, seed_for(name), resamples),
            "capacity_feasible_and_not_above_cpsat": feasible_equal,
        }
    return out


def summarise(cfg: dict, recs: list[dict], section: str = "exp_b") -> list[dict]:
    """One summary per (jobs, contention, slack) cell, in config order."""
    sec = cfg[section]
    cells = []
    for n in sec["jobs"]:
        for cl, cv in sec["contention"].items():
            for sl, sv in sec["slack"].items():
                cell_recs = [
                    r for r in recs if r["n_jobs"] == n and r["contention"] == cl and r["slack"] == sl
                ]
                boot_seed = common.seeds_bootstrap(cfg, section, n, cl, sl)
                cell = {
                    "n_jobs": n,
                    "contention": cl,
                    "contention_target": cv,
                    "slack": sl,
                    "slack_ratio": sv,
                    **cell_summary(
                        cell_recs, boot_seed, sec["bootstrap_resamples"], tuple(sec["crossover_min_paired"])
                    ),
                }
                w = wiesner_summary(
                    cell_recs,
                    lambda name, n=n, cl=cl, sl=sl: common.seeds_bootstrap(cfg, section, n, cl, sl, name),
                    sec["bootstrap_resamples"],
                )
                if w:
                    cell["wiesner"] = w
                cells.append(cell)
    return cells


def long_limit_tasks(sec: dict, cells: list[dict], n_inst: int) -> list[tuple]:
    ll = sec.get("long_limit")
    if not ll:
        return []
    tasks = []
    for c in cells:
        feas = c["cpsat_status_counts"].get("FEASIBLE", 0)
        if c["n_jobs"] == ll["jobs"] and feas / c["n_instances"] > ll["feasible_share_above"]:
            tasks += [
                (
                    c["n_jobs"],
                    c["contention"],
                    c["contention_target"],
                    c["slack"],
                    c["slack_ratio"],
                    i,
                    ll["max_deterministic_time"],
                )
                for i in range(min(ll["n_instances"], n_inst))
            ]
    return tasks


def long_limit_summary(cfg: dict, section: str, recs: list[dict], long_recs: list[dict]) -> dict:
    sec = cfg[section]
    ll = sec["long_limit"]
    by_key = {r["key"]: r for r in recs}
    cells: dict[tuple, list] = {}
    for lr in sorted(long_recs, key=lambda r: r["key"]):
        main = by_key[lr["key"]]
        g = main["greedy"]["carbon_g"] if main["greedy"]["unscheduled"] == 0 else None
        c_long = lr["cpsat"]["carbon_g"]
        cells.setdefault((main["n_jobs"], main["contention"], main["slack"]), []).append(
            {
                "i": main["i"],
                "status": main["cpsat"]["status"],
                "status_long": lr["cpsat"]["status"],
                "det_time": main["cpsat"]["det_time"],
                "det_time_long": lr["cpsat"]["det_time"],
                "objective_scaled": main["cpsat"]["objective_scaled"],
                "objective_scaled_long": lr["cpsat"]["objective_scaled"],
                "bound_scaled_long": lr["cpsat"]["bound_scaled"],
                "gap_pct": main["gap_pct"],
                "gap_pct_long": None if g is None or c_long is None else (g - c_long) / g * 100.0,
            }
        )
    out = []
    for (n, cl, sl), items in cells.items():
        pairs = [x for x in items if x["gap_pct"] is not None and x["gap_pct_long"] is not None]
        boot = common.seeds_bootstrap(cfg, section, "long_limit", n, cl, sl)
        rs = sec["bootstrap_resamples"]
        st_long: dict[str, int] = {}
        for x in items:
            st_long[x["status_long"]] = st_long.get(x["status_long"], 0) + 1
        out.append(
            {
                "n_jobs": n,
                "contention": cl,
                "slack": sl,
                "n_instances": len(items),
                "status_long_counts": dict(sorted(st_long.items())),
                "objective_improved": sum(
                    1
                    for x in items
                    if x["objective_scaled"] is not None
                    and x["objective_scaled_long"] is not None
                    and x["objective_scaled_long"] < x["objective_scaled"]
                ),
                "n_paired": len(pairs),
                "gap_pct": common.bootstrap_mean_ci([x["gap_pct"] for x in pairs], boot, rs),
                "gap_pct_long": common.bootstrap_mean_ci([x["gap_pct_long"] for x in pairs], boot + 1, rs),
                "gap_change_pp": common.bootstrap_mean_ci(
                    [x["gap_pct_long"] - x["gap_pct"] for x in pairs], boot + 2, rs
                ),
                "instances": items,
            }
        )
    return {"config": ll, "cells": out}


def read_checkpoint(path: Path, fingerprint: str) -> dict[str, dict]:
    """Finished records written by the same code; a line cut off by a crash is ignored."""
    done: dict[str, dict] = {}
    if path.exists():
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if row.pop("_code", None) == fingerprint:
                done[row["key"]] = row
    return done


def run_checkpointed(
    pool, fn, tasks: list[tuple], path: Path, fingerprint: str, fresh: bool, key=task_key
) -> dict:
    """Run ``fn`` on every task that is not in the checkpoint; save each record at once."""
    done = {} if fresh else read_checkpoint(path, fingerprint)
    todo = [t for t in tasks if key(t) not in done]
    print(f"  {path.stem}: {len(tasks)} tasks, {len(tasks) - len(todo)} already done", flush=True)
    path.parent.mkdir(parents=True, exist_ok=True)
    t0 = time.perf_counter()
    with open(path, "w" if fresh else "a", encoding="utf-8") as fh:
        fh.write("\n" if not fresh and path.stat().st_size else "")  # never append to a cut-off line
        for k, rec in enumerate(pool.imap_unordered(fn, todo), 1):
            fh.write(json.dumps({**rec, "_code": fingerprint}) + "\n")
            fh.flush()
            done[rec["key"]] = rec
            if k % 25 == 0 or k == len(todo):
                print(f"  {k}/{len(todo)} done, {time.perf_counter() - t0:.0f}s elapsed", flush=True)
    return done


def build_tasks(sec: dict, limit: int | None) -> list[tuple]:
    n_inst = limit or sec["n_instances"]
    tasks = [
        (n, cl, cv, sl, sv, i)
        for n in sec["jobs"]
        for cl, cv in sec["contention"].items()
        for sl, sv in sec["slack"].items()
        for i in range(n_inst)
    ]
    # Largest instances first so the long solves start early.
    return sorted(tasks, key=lambda t: (-t[0], t[1], t[3], t[5]))


def main() -> int:
    ap = argparse.ArgumentParser(description="Experiments B and D (crossover)")
    ap.add_argument("--section", default="exp_b", choices=("exp_b", "exp_d", "exp_b_trace", *SCALING))
    ap.add_argument("--window", help="data window (default: the section's first window)")
    ap.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 2))
    ap.add_argument("--limit", type=int, help="instances per cell (smoke runs only)")
    ap.add_argument("--jobs", type=int, nargs="*", help="restrict job counts (smoke runs only)")
    ap.add_argument("--out", help="output JSON (default: results/<output>[_<window>].json)")
    ap.add_argument("--figures-only", action="store_true")
    ap.add_argument("--fresh", action="store_true", help="ignore the partial-results file")
    ap.add_argument(
        "--warm-start",
        action="store_true",
        help="hint CP-SAT with greedy's schedule where greedy is complete; output suffix _warm",
    )
    args = ap.parse_args()

    cfg = common.load_config()
    section = args.section
    sec = cfg[section]
    window = args.window or sec["windows"][0]
    if window not in sec["windows"]:
        raise SystemExit(f"{section}: window {window!r} not in {sec['windows']}")
    warm = bool(args.warm_start)
    stem = output_name(sec, window, warm)
    out = Path(args.out) if args.out else common.RESULTS / f"{stem}.json"

    if not args.figures_only:
        if args.jobs:
            sec["jobs"] = args.jobs
        smoke = bool(args.limit or args.jobs)
        n_inst = args.limit or sec["n_instances"]
        tasks = build_tasks(sec, args.limit)
        prov = common.provenance(cfg, window)  # recorded before any solve
        fingerprint = prov["git"]["code_sha256"]
        tmp = common.RESULTS / "tmp"
        name = f"{stem}{'_smoke' if smoke else ''}"
        print(
            f"{section} [{window}]{' warm start' if warm else ''}: {len(tasks)} instances, "
            f"{args.workers} workers",
            flush=True,
        )
        with Pool(args.workers, initializer=_init_worker, initargs=(cfg, section, window, warm)) as pool:
            partial = tmp / f"{name}_partial.jsonl"
            done = run_checkpointed(pool, run_instance, tasks, partial, fingerprint, args.fresh)
            recs = [done[task_key(t)] for t in sorted(tasks, key=lambda t: (t[0], t[1], t[3], t[5]))]
            cells = summarise(cfg, recs, section)

            long_tasks = long_limit_tasks(sec, cells, n_inst)
            long_recs = []
            if long_tasks:
                partial = tmp / f"{name}_long_partial.jsonl"
                done_long = run_checkpointed(pool, run_long, long_tasks, partial, fingerprint, args.fresh)
                long_recs = [done_long[task_key(t)] for t in long_tasks]

        result = {
            "experiment": sec["experiment"],
            "section": section,
            "window": window,
            **({"warm_start": True} if warm else {}),
            "figure_prefix": figure_prefix(sec, window, warm),
            "description": (
                "gap% = (greedy - cpsat) / greedy * 100 on actual CI; "
                "crossover = bootstrap 95% CI lower bound > 0"
            ),
            **prov,
            **({"trace": common.trace_info()} if sec.get("workload") == "trace" else {}),
            "finished_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "config": {section: sec, "solver": cfg["solver"], "seeds": cfg["seeds"]},
            "solver_params": SolverParams.from_config(cfg["solver"]).as_dict(),
            "workload_defaults": workload_defaults(sec),
            "run": {
                "workers": args.workers,
                "smoke": smoke,
                "os": sys.platform,
                "wall_times_note": f"measured with {args.workers} concurrent single-thread solves",
            },
            "cells": cells,
            "long_limit": long_limit_summary(cfg, section, recs, long_recs)
            if sec.get("long_limit")
            else None,
            "instances": recs,
        }
        common.write_json(out, result)
        print(f"wrote {out}")

    import plots

    if section in SCALING:
        files = [out.parent / f"{cfg[s]['output']}.json" for s in SCALING]
        if all(f.exists() for f in files):
            print(f"wrote {plots.scaling_figure(files, out.parent)}")
        return 0
    for f in plots.exp_b_figures(out, out.parent):
        print(f"wrote {f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
