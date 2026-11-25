"""Experiment B: where does CP-SAT beat greedy? (the crossover map)

One command:  python experiments/exp_crossover.py [--workers K]
Writes:       results/exp_b_crossover.json, results/fig_b_gap_heatmap.pdf,
              results/fig_b_runtime.pdf

Design (all settings in experiments/config.yaml, section exp_b):
* CI: oracle (the API ``actual`` field) for scheduling and for scoring.
* Grid: jobs x contention x slack; N seeded instances per cell.
* Common random numbers: instance i of a given job count uses the same jobs
  (durations, releases, demands, power) and the same CI start slot in every
  contention/slack cell; only deadlines (slack) and capacity (contention) change.
* Methods: CP-SAT, greedy, ASAP.
* gap% = (greedy - cpsat) / greedy * 100 per instance, on instances where both
  placed every job; mean with a percentile bootstrap 95% CI.
  Crossover cell = CI lower bound > 0.
* Nothing is dropped: every instance, including time-limited and infeasible
  ones, is in the JSON with its CP-SAT status.
* Per-instance results are appended to results/tmp/exp_b_partial.jsonl so an
  interrupted run resumes where it stopped (only if the code fingerprint matches).
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from multiprocessing import Pool
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import common  # noqa: E402

from src import jobs as J  # noqa: E402
from src import metrics as M  # noqa: E402
from src import seeds  # noqa: E402
from src.scheduler import asap, cpsat, greedy  # noqa: E402
from src.scheduler.params import SolverParams  # noqa: E402

OUT_JSON = common.RESULTS / "exp_b_crossover.json"
PARTIAL = common.RESULTS / "tmp" / "exp_b_partial.jsonl"

_STATE: dict = {}


def _init_worker(cfg: dict) -> None:
    _STATE["cfg"] = cfg
    _STATE["series"] = common.load_window(cfg, cfg["exp_b"]["window"])
    _STATE["params"] = SolverParams.from_config(cfg["solver"])


def task_key(t: tuple) -> str:
    n, c_label, _, s_label, _, i = t
    return f"{n}|{c_label}|{s_label}|{i}"


def run_instance(task: tuple) -> dict:
    n, c_label, c_val, s_label, s_val, i = task
    cfg, series, params = _STATE["cfg"], _STATE["series"], _STATE["params"]
    eb = cfg["exp_b"]
    base = cfg["seeds"]["base"]

    jobs_seed = seeds.derive_seed(base, "exp_b", "jobs", n, i)
    offset_seed = seeds.derive_seed(base, "exp_b", "offset", n, i)
    # Offset is drawn so that the longest horizon (loosest slack) fits; shared by all cells.
    h_max = max(
        J.required_horizon(
            J.generate_jobs(J.WorkloadSpec(n_jobs=n, slack_ratio=s), jobs_seed), eb["tail_slots"]
        )
        for s in eb["slack"].values()
    )
    starts_ok = series.valid_starts(h_max, (eb["ci_mode"], "oracle"))
    offset = starts_ok[seeds.rand_int(seeds.rng(offset_seed), 0, len(starts_ok) - 1)]

    spec = J.WorkloadSpec(n_jobs=n, slack_ratio=s_val)
    job_set = J.generate_jobs(spec, jobs_seed)
    horizon = J.required_horizon(job_set, eb["tail_slots"])
    ci_sched = series.ci(eb["ci_mode"])[offset : offset + horizon]
    ci_actual = series.actual[offset : offset + horizon]
    inst = J.build_instance(job_set, ci_sched, c_val, cfg["data"]["slot_minutes"])

    rec = {
        "key": task_key(task),
        "n_jobs": n,
        "contention": c_label,
        "slack": s_label,
        "i": i,
        "jobs_seed": jobs_seed,
        "offset_slot": offset,
        "start_utc": series.slot_time(offset).strftime("%Y-%m-%dT%H:%MZ"),
        "horizon": horizon,
        "capacity": inst.capacity["gpu"],
        "realised_contention": J.realised_contention(job_set, inst.capacity)["gpu"],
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

    res = cpsat.solve(inst, params)
    c_sched = res.schedule
    rec["cpsat"] = {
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
    if g_sched.is_complete and c_sched.is_complete:
        g, c = rec["greedy"]["carbon_g"], rec["cpsat"]["carbon_g"]
        rec["gap_pct"] = (g - c) / g * 100.0
    else:
        rec["gap_pct"] = None
    return rec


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
                sum(x["carbon_g"] for x in complete) / len(complete) / 1000 if complete else None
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
    return {
        "n_instances": len(cell_recs),
        "realised_contention_mean": sum(r["realised_contention"] for r in cell_recs) / len(cell_recs),
        "cpsat_status_counts": status_counts,
        # Status of the CP-SAT solves behind the gap: a FEASIBLE (time-limited) incumbent
        # makes that instance's gap a lower bound on the optimal-vs-greedy gap.
        "paired_cpsat_status_counts": _status_counts(paired),
        "methods": {m: method(m) for m in ("cpsat", "greedy", "asap")},
        "paired_mean_carbon_kg": {
            "cpsat": sum(r["cpsat"]["carbon_g"] for r in paired) / len(paired) / 1000 if paired else None,
            "greedy": sum(r["greedy"]["carbon_g"] for r in paired) / len(paired) / 1000 if paired else None,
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
    }


def summarise(cfg: dict, recs: list[dict]) -> list[dict]:
    """One summary per (jobs, contention, slack) cell, in config order."""
    eb = cfg["exp_b"]
    cells = []
    for n in eb["jobs"]:
        for cl, cv in eb["contention"].items():
            for sl, sv in eb["slack"].items():
                cell_recs = [
                    r for r in recs if r["n_jobs"] == n and r["contention"] == cl and r["slack"] == sl
                ]
                boot_seed = common.seeds_bootstrap(cfg, "exp_b", n, cl, sl)
                cells.append(
                    {
                        "n_jobs": n,
                        "contention": cl,
                        "contention_target": cv,
                        "slack": sl,
                        "slack_ratio": sv,
                        **cell_summary(
                            cell_recs, boot_seed, eb["bootstrap_resamples"], tuple(eb["crossover_min_paired"])
                        ),
                    }
                )
    return cells


def build_tasks(cfg: dict, limit: int | None) -> list[tuple]:
    eb = cfg["exp_b"]
    n_inst = limit or eb["n_instances"]
    tasks = [
        (n, cl, cv, sl, sv, i)
        for n in eb["jobs"]
        for cl, cv in eb["contention"].items()
        for sl, sv in eb["slack"].items()
        for i in range(n_inst)
    ]
    # Largest instances first so the long solves start early.
    return sorted(tasks, key=lambda t: (-t[0], t[1], t[3], t[5]))


def main() -> int:
    ap = argparse.ArgumentParser(description="Experiment B (crossover)")
    ap.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 2))
    ap.add_argument("--limit", type=int, help="instances per cell (smoke runs only)")
    ap.add_argument("--jobs", type=int, nargs="*", help="restrict job counts (smoke runs only)")
    ap.add_argument("--out", default=str(OUT_JSON))
    ap.add_argument("--figures-only", action="store_true")
    ap.add_argument("--fresh", action="store_true", help="ignore the partial-results file")
    args = ap.parse_args()
    out = Path(args.out)

    if not args.figures_only:
        cfg = common.load_config()
        if args.jobs:
            cfg["exp_b"]["jobs"] = args.jobs
        smoke = bool(args.limit or args.jobs)
        tasks = build_tasks(cfg, args.limit)
        prov = common.provenance(cfg, cfg["exp_b"]["window"])  # recorded before any solve
        fingerprint = prov["git"]["code_sha256"]
        partial = PARTIAL if not smoke else PARTIAL.with_name("exp_b_smoke.jsonl")
        done: dict[str, dict] = {}
        if partial.exists() and not args.fresh:
            for line in partial.read_text(encoding="utf-8").splitlines():
                row = json.loads(line)
                if row.get("_code") == fingerprint:
                    done[row["key"]] = row
        todo = [t for t in tasks if task_key(t) not in done]
        print(
            f"exp_b: {len(tasks)} instances, {len(done)} already done, {len(todo)} to run, "
            f"{args.workers} workers",
            flush=True,
        )
        partial.parent.mkdir(parents=True, exist_ok=True)
        t0 = time.perf_counter()
        with (
            open(partial, "w" if args.fresh else "a", encoding="utf-8") as fh,
            Pool(args.workers, initializer=_init_worker, initargs=(cfg,)) as pool,
        ):
            for k, rec in enumerate(pool.imap_unordered(run_instance, todo), 1):
                rec["_code"] = fingerprint
                fh.write(json.dumps(rec) + "\n")
                fh.flush()
                done[rec["key"]] = rec
                if k % 25 == 0 or k == len(todo):
                    print(f"  {k}/{len(todo)} done, {time.perf_counter() - t0:.0f}s elapsed", flush=True)

        eb = cfg["exp_b"]
        recs = [done[task_key(t)] for t in sorted(tasks, key=lambda t: (t[0], t[1], t[3], t[5]))]
        for r in recs:
            r.pop("_code", None)
        cells = summarise(cfg, recs)
        result = {
            "experiment": "B_crossover",
            "description": (
                "gap% = (greedy - cpsat) / greedy * 100 on actual CI; "
                "crossover = bootstrap 95% CI lower bound > 0"
            ),
            **prov,
            "finished_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "config": {"exp_b": eb, "solver": cfg["solver"], "seeds": cfg["seeds"]},
            "solver_params": SolverParams.from_config(cfg["solver"]).as_dict(),
            "workload_defaults": J.WorkloadSpec(n_jobs=0, slack_ratio=0).as_dict(),
            "run": {
                "workers": args.workers,
                "smoke": smoke,
                "os": sys.platform,
                "wall_times_note": f"measured with {args.workers} concurrent single-thread solves",
            },
            "cells": cells,
            "instances": recs,
        }
        common.write_json(out, result)
        print(f"wrote {out}")

    import plots

    for f in plots.exp_b_figures(out, out.parent):
        print(f"wrote {f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
