"""Experiment A: savings vs slack under several CI information modes.

One command:  python experiments/exp_slack.py [--section exp_a|exp_a_trace|...] [--workers K]
Writes:       results/exp_a_slack.json, results/fig_a_savings.pdf
              results/exp_a_trace.json (section exp_a_trace; no figure)
              results/exp_a_issued.json, results/exp_a_trace_issued.json (likewise)

Design (experiments/config.yaml, section exp_a):
* Info modes: oracle (API actual), forecast (API forecast, as returned by the
  API), persistence (actual lagged 24 h). Each method schedules on the mode's
  CI; every schedule is scored on the actual CI.
* Methods: CP-SAT, greedy, and the two Wiesner-style strategies
  (src/scheduler/wiesner.py: non-interrupting and interrupting), which schedule
  each job on its own and ignore capacity, as in their paper; their capacity
  violations are counted. Savings % = (ASAP - method) / ASAP x 100 on actual
  CI, where ASAP is the carbon-unaware scheduler of src/scheduler/asap.py.
  Savings are not clamped: negative values are kept and counted.
* Slack sweep, fixed job count and contention, N instances per slack, each
  window reported separately.
* Common random numbers: instance i of a window has the same jobs and the same
  CI start slot at every slack level and in every mode.
* Section ``exp_a_trace``: the same experiment at its largest slack, with jobs
  sampled from the Alibaba GPU cluster trace (src/trace.py). Slot 0 is midnight,
  on the weekday of the sampled trace day.
* Sections ``exp_a_issued`` and ``exp_a_trace_issued``: other windows and two more
  modes, issued and last_day, which hold only what was known at the instance's start
  slot (src/issued.py). The stored forecast is the API's last version, and persistence
  uses values from after the start for slots more than 24 h ahead.
"""

from __future__ import annotations

import argparse
import os
import sys
import time
from multiprocessing import Pool
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import common  # noqa: E402

from src import issued, seeds  # noqa: E402
from src import jobs as J  # noqa: E402
from src import metrics as M  # noqa: E402
from src import trace as T  # noqa: E402
from src.scheduler import asap, cpsat, greedy, wiesner  # noqa: E402
from src.scheduler.params import SolverParams  # noqa: E402

OUTPUT = {
    "exp_a": "exp_a_slack",
    "exp_a_trace": "exp_a_trace",
    "exp_a_issued": "exp_a_issued",
    "exp_a_trace_issued": "exp_a_trace_issued",
}
_STATE: dict = {}


def load_information(cfg: dict, section: str) -> dict:
    """Window -> what was known at each slot; empty for sections without such modes."""
    ea = cfg[section]
    if not set(ea["modes"]) & set(issued.MODES):
        return {}
    return {w: common.load_information(cfg, w, ea["max_age_slots"]) for w in ea["windows"]}


def _init_worker(cfg: dict, section: str = "exp_a", info: dict | None = None) -> None:
    _STATE["cfg"] = cfg
    _STATE["section"] = section
    _STATE["info"] = info or {}
    _STATE["series"] = {w: common.load_window(cfg, w) for w in cfg[section]["windows"]}
    _STATE["params"] = SolverParams.from_config(cfg["solver"])


def make_jobs(ea: dict, slack: float, seed: int):
    if ea.get("workload", "default") == "trace":
        return T.sample_jobs(common.trace_pool(), T.TraceSpec(n_jobs=ea["n_jobs"], slack_ratio=slack), seed)[
            0
        ]
    return J.generate_jobs(J.WorkloadSpec(n_jobs=ea["n_jobs"], slack_ratio=slack), seed)


def planning_ci(series, info: dict, mode: str, offset: int, horizon: int) -> tuple[float, ...]:
    """The CI that a scheduler plans with when it decides at slot ``offset``."""
    if mode in issued.MODES:
        return issued.extend(info[mode][offset], horizon)
    return series.ci(mode)[offset : offset + horizon]


def instance_offset(
    cfg: dict, series, window: str, i: int, section: str = "exp_a", info: dict | None = None
) -> tuple[int, int]:
    """Jobs seed and CI start slot for instance i of a window (shared by all slacks/modes)."""
    ea, base = cfg[section], cfg["seeds"]["base"]
    jobs_seed = seeds.derive_seed(base, section, "jobs", window, i)
    offset_seed = seeds.derive_seed(base, section, "offset", window, i)
    h_max = max(J.required_horizon(make_jobs(ea, s, jobs_seed), ea["tail_slots"]) for s in ea["slack"])
    known = [m for m in ea["modes"] if m in issued.MODES]
    ok = series.valid_starts(h_max, tuple(m for m in ea["modes"] if m not in known))
    ok = [t for t in ok if all(info[m][t] is not None for m in known)]
    if ea.get("workload", "default") == "trace":
        spec = T.TraceSpec(n_jobs=ea["n_jobs"], slack_ratio=0)
        ok = T.aligned_starts(ok, series.slot_time, T.sample_jobs(common.trace_pool(), spec, jobs_seed)[1])
    return jobs_seed, ok[seeds.rand_int(seeds.rng(offset_seed), 0, len(ok) - 1)]


def build_instances(
    cfg: dict, series, window: str, i: int, slack: float, section: str = "exp_a", info: dict | None = None
):
    """Instance per mode (same jobs and capacity, different CI) plus the actual CI slice."""
    ea = cfg[section]
    jobs_seed, offset = instance_offset(cfg, series, window, i, section, info)
    job_set = make_jobs(ea, slack, jobs_seed)
    horizon = J.required_horizon(job_set, ea["tail_slots"])
    ci_actual = series.actual[offset : offset + horizon]
    insts = {
        mode: J.build_instance(
            job_set,
            planning_ci(series, info, mode, offset, horizon),
            ea["contention"],
            cfg["data"]["slot_minutes"],
        )
        for mode in ea["modes"]
    }
    meta = {
        "jobs_seed": jobs_seed,
        "offset_slot": offset,
        "start_utc": series.slot_time(offset).strftime("%Y-%m-%dT%H:%MZ"),
        "horizon": horizon,
        "capacity": insts["oracle"].capacity["gpu"],
        "realised_contention": J.realised_contention(job_set, insts["oracle"].capacity)["gpu"],
    }
    return insts, ci_actual, meta


def _score(sched, ci_actual, asap_sched) -> dict:
    out = {
        "unscheduled": M.infeasible_count(sched),
        "late": M.deadline_violations(sched),
        "capacity_violations": M.capacity_violations(sched),
        "carbon_g": M.carbon_g(sched, ci_actual) if sched.is_complete else None,
    }
    try:
        out["savings_pct"] = M.savings_pct(sched, asap_sched, ci_actual)
    except M.IncompleteScheduleError:
        out["savings_pct"] = None
    return out


def run_task(task: tuple) -> dict:
    window, s_idx, i = task
    cfg, params, section = _STATE["cfg"], _STATE["params"], _STATE["section"]
    ea = cfg[section]
    slack = ea["slack"][s_idx]
    insts, ci_actual, meta = build_instances(
        cfg, _STATE["series"][window], window, i, slack, section, _STATE["info"].get(window)
    )

    asap_sched = asap.schedule(insts["oracle"])  # ASAP ignores CI, so the mode does not matter
    rec = {
        "key": f"{window}|{slack}|{i}",
        "window": window,
        "slack": slack,
        "i": i,
        **meta,
        "asap": {
            "unscheduled": M.infeasible_count(asap_sched),
            "late": M.deadline_violations(asap_sched),
            "capacity_violations": M.capacity_violations(asap_sched),
            "carbon_g": M.carbon_g(asap_sched, ci_actual),
        },
        "modes": {},
    }
    for mode in ea["modes"]:
        inst = insts[mode]
        res = cpsat.solve(inst, params)
        c = _score(res.schedule, ci_actual, asap_sched)
        c.update(status=res.status, det_time=res.deterministic_time, wall_s=res.wall_time_s)
        g = _score(greedy.schedule(inst), ci_actual, asap_sched)
        rec["modes"][mode] = {"cpsat": c, "greedy": g}
        if "wiesner_ni" in ea["methods"]:
            rec["modes"][mode]["wiesner_ni"] = _score(wiesner.non_interrupting(inst), ci_actual, asap_sched)
        if "wiesner_int" in ea["methods"]:
            rec["modes"][mode]["wiesner_int"] = _score_slots(
                wiesner.interrupting(inst), ci_actual, asap_sched
            )
    return rec


def _score_slots(slot_sched, ci_actual, asap_sched) -> dict:
    """Score a preemptive (slot) schedule like ``_score`` scores a normal one."""
    carbon = slot_sched.carbon_g(ci_actual)
    base = M.carbon_g(asap_sched, ci_actual) if asap_sched.is_complete else None
    return {
        "unscheduled": 0,
        "late": slot_sched.deadline_violations(),
        "capacity_violations": slot_sched.capacity_violations(),
        "carbon_g": carbon,
        "savings_pct": None if not base else (base - carbon) / base * 100.0,
        "interruptions": slot_sched.interruptions(),
    }


def summarise(cfg: dict, recs: list[dict], section: str = "exp_a") -> list[dict]:
    ea = cfg[section]
    cells = []
    for window in ea["windows"]:
        for mode in ea["modes"]:
            for slack in ea["slack"]:
                rs = [r for r in recs if r["window"] == window and r["slack"] == slack]
                for method in ea["methods"]:
                    xs = [r["modes"][mode][method] for r in rs]
                    sav = [x["savings_pct"] for x in xs if x["savings_pct"] is not None]
                    boot = common.seeds_bootstrap(cfg, section, window, mode, slack, method)
                    cell = {
                        "window": window,
                        "mode": mode,
                        "slack_ratio": slack,
                        "method": method,
                        "n_instances": len(rs),
                        "savings_pct": {
                            **common.bootstrap_mean_ci(sav, boot, ea["bootstrap_resamples"]),
                            "min": min(sav) if sav else None,
                            "max": max(sav) if sav else None,
                        },
                        "negative_savings_instances": sum(1 for v in sav if v < 0),
                        "instances_with_unscheduled": sum(1 for x in xs if x["unscheduled"] > 0),
                        "late_jobs_total": sum(x["late"] for x in xs),
                        "capacity_violations_total": sum(x["capacity_violations"] for x in xs),
                        "instances_with_capacity_violation": sum(
                            1 for x in xs if x["capacity_violations"] > 0
                        ),
                        "asap_instances_with_late": sum(1 for r in rs if r["asap"]["late"] > 0),
                        "asap_late_jobs_total": sum(r["asap"]["late"] for r in rs),
                        "asap_instances_with_unscheduled": sum(1 for r in rs if r["asap"]["unscheduled"] > 0),
                    }
                    if method == "cpsat":
                        counts: dict[str, int] = {}
                        for x in xs:
                            counts[x["status"]] = counts.get(x["status"], 0) + 1
                        cell["cpsat_status_counts"] = dict(sorted(counts.items()))
                        cell["cpsat_det_time"] = common.quantiles([x["det_time"] for x in xs])
                    cells.append(cell)
    return cells


def paired_differences(cfg: dict, recs: list[dict], section: str) -> list[dict]:
    """Mean difference in savings (percentage points) between two modes, same instances."""
    ea, out = cfg[section], []
    for window in ea["windows"]:
        for slack in ea["slack"]:
            rs = [r["modes"] for r in recs if r["window"] == window and r["slack"] == slack]
            for method in ea["methods"]:
                for a, b in ea["paired_modes"]:
                    pairs = [(m[a][method]["savings_pct"], m[b][method]["savings_pct"]) for m in rs]
                    diff = [x - y for x, y in pairs if x is not None and y is not None]
                    boot = common.seeds_bootstrap(cfg, section, "paired", window, slack, method, a, b)
                    out.append(
                        {
                            "window": window,
                            "slack_ratio": slack,
                            "method": method,
                            "modes": [a, b],
                            "difference_pp": common.bootstrap_mean_ci(diff, boot, ea["bootstrap_resamples"]),
                        }
                    )
    return out


def main() -> int:
    ap = argparse.ArgumentParser(description="Experiment A (slack x information mode)")
    ap.add_argument("--section", default="exp_a", choices=tuple(OUTPUT))
    ap.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 2))
    ap.add_argument("--limit", type=int, help="instances per slack (smoke runs only)")
    ap.add_argument("--out", help="output JSON (default: results/<section's name>.json)")
    ap.add_argument("--figures-only", action="store_true")
    args = ap.parse_args()
    section = args.section
    out = Path(args.out) if args.out else common.RESULTS / f"{OUTPUT[section]}.json"

    if not args.figures_only:
        cfg = common.load_config()
        ea = cfg[section]
        n_inst = args.limit or ea["n_instances"]
        prov = common.provenance_multi(cfg, ea["windows"])
        tasks = [(w, k, i) for w in ea["windows"] for k in range(len(ea["slack"])) for i in range(n_inst)]
        print(f"{section}: {len(tasks)} instances, {args.workers} workers", flush=True)
        info = load_information(cfg, section)
        t0 = time.perf_counter()
        with Pool(args.workers, initializer=_init_worker, initargs=(cfg, section, info)) as pool:
            recs = pool.map(run_task, tasks, chunksize=1)
        print(f"  done in {time.perf_counter() - t0:.0f}s", flush=True)
        result = {
            "experiment": {"exp_a": "A_slack", "exp_a_trace": "A_slack_trace"}.get(section, section),
            "description": (
                "savings % = (ASAP - method) / ASAP * 100, scheduled on the mode's CI, scored on actual CI"
            ),
            **prov,
            **({"trace": common.trace_info()} if ea.get("workload") == "trace" else {}),
            **({"archive": {f.name: common.sha256_file(f) for f in common.issued_files()}} if info else {}),
            "finished_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "config": {section: ea, "solver": cfg["solver"], "seeds": cfg["seeds"]},
            "solver_params": SolverParams.from_config(cfg["solver"]).as_dict(),
            "workload_defaults": (
                T.TraceSpec(n_jobs=0, slack_ratio=0)
                if ea.get("workload") == "trace"
                else J.WorkloadSpec(n_jobs=0, slack_ratio=0)
            ).as_dict(),
            "run": {"workers": args.workers, "smoke": bool(args.limit), "os": sys.platform},
            "cells": summarise(cfg, recs, section),
            **({"paired": paired_differences(cfg, recs, section)} if "paired_modes" in ea else {}),
            "instances": recs,
        }
        common.write_json(out, result)
        print(f"wrote {out}")

    if section != "exp_a":  # one slack value: a table, not a figure
        return 0
    import plots

    for f in plots.exp_a_figures(out, out.parent):
        print(f"wrote {f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
