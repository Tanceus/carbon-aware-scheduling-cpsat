"""Experiment C: how much do savings depend on the choice of counterfactual?

One command:  python experiments/exp_baseline.py [--section exp_c|exp_c_issued] [--workers K]
Writes:       results/exp_c_baseline.json, results/fig_c_baselines.pdf
              results/exp_c_issued.json (section exp_c_issued: the instances and modes
              of exp_a_issued; no figure)

Design (experiments/config.yaml, sections exp_a and exp_c):
* The same instances as Experiment A at slack ``exp_c.slack`` (same seeds,
  same CI start slots), every information mode, both windows.
* The CP-SAT schedule (scheduled on the mode's CI) is compared with three
  carbon-unaware counterfactuals from src/baselines.py, all capacity-aware and
  all scored on actual CI:
    - asap:         every job as early as capacity allows;
    - latest_start: every job as late as its deadline allows;
    - random_start: ``exp_c.random_draws`` seeded random feasible schedules;
      the counterfactual carbon is the mean over the draws that placed every job.
* Savings % = (baseline - CP-SAT) / baseline x 100, bootstrap 95% CI over
  instances; the result is reported as the range across the three baselines.
* If the matching result of Experiment A exists, CP-SAT carbon here is checked against it
  instance by instance (same code, same seeds: must be identical).
"""

from __future__ import annotations

import argparse
import json
import math
import os
import sys
import time
from multiprocessing import Pool
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import common  # noqa: E402
import exp_slack  # noqa: E402

from src import baselines as B  # noqa: E402
from src import metrics as M  # noqa: E402
from src import seeds  # noqa: E402
from src.scheduler import cpsat  # noqa: E402
from src.scheduler.params import SolverParams  # noqa: E402

OUTPUT = {"exp_c": "exp_c_baseline", "exp_c_issued": "exp_c_issued"}
INSTANCES = {"exp_c": "exp_a", "exp_c_issued": "exp_a_issued"}  # section of Experiment A
BASELINES = ("asap", "latest_start", "random_start")
_STATE: dict = {}


def _init_worker(cfg: dict, section: str = "exp_c", info: dict | None = None) -> None:
    exp_slack._init_worker(cfg, INSTANCES[section], info)
    _STATE.update({**exp_slack._STATE, "section": section})


def run_task(task: tuple) -> dict:
    window, i = task
    cfg, params, section = _STATE["cfg"], _STATE["params"], _STATE["section"]
    ec, base = cfg[section], cfg["seeds"]["base"]
    insts, ci_actual, meta = exp_slack.build_instances(
        cfg,
        _STATE["series"][window],
        window,
        i,
        ec["slack"],
        INSTANCES[section],
        _STATE["info"].get(window),
    )
    ref = insts["oracle"]  # baselines ignore CI; any mode's instance has the same jobs and capacity

    base_carbon: dict[str, float | None] = {}
    a = B.asap(ref)
    base_carbon["asap"] = M.carbon_g(a, ci_actual) if a.is_complete else None
    late = B.latest_start(ref)
    base_carbon["latest_start"] = M.carbon_g(late, ci_actual) if late.is_complete else None
    draws = []
    for k in range(ec["random_draws"]):
        sched = B.random_start(ref, seeds.derive_seed(base, section, "random", window, i, k))
        if sched.is_complete:
            draws.append(M.carbon_g(sched, ci_actual))
    base_carbon["random_start"] = math.fsum(draws) / len(draws) if draws else None

    rec = {
        "key": f"{window}|{ec['slack']}|{i}",
        "window": window,
        "i": i,
        **meta,
        "baseline_carbon_g": base_carbon,
        "asap_late": M.deadline_violations(a),
        "latest_start_unscheduled": M.infeasible_count(late),
        "random_complete_draws": len(draws),
        "modes": {},
    }
    for mode, inst in insts.items():
        res = cpsat.solve(inst, params)
        c = M.carbon_g(res.schedule, ci_actual) if res.schedule.is_complete else None
        rec["modes"][mode] = {
            "status": res.status,
            "carbon_g": c,
            "savings_pct": {
                b: (None if c is None or v is None else (v - c) / v * 100.0) for b, v in base_carbon.items()
            },
        }
    return rec


def summarise(cfg: dict, recs: list[dict], section: str = "exp_c") -> list[dict]:
    ea, ec = cfg[INSTANCES[section]], cfg[section]
    cells = []
    for window in ea["windows"]:
        rs = [r for r in recs if r["window"] == window]
        for mode in ea["modes"]:
            per_base = {}
            for b in BASELINES:
                vals = [r["modes"][mode]["savings_pct"][b] for r in rs]
                vals = [v for v in vals if v is not None]
                boot = common.seeds_bootstrap(cfg, section, window, mode, b)
                per_base[b] = {
                    **common.bootstrap_mean_ci(vals, boot, ec["bootstrap_resamples"]),
                    "negative_instances": sum(1 for v in vals if v < 0),
                }
            means = {b: v["mean"] for b, v in per_base.items() if v["mean"] is not None}
            cells.append(
                {
                    "window": window,
                    "mode": mode,
                    "n_instances": len(rs),
                    "savings_pct": per_base,
                    "range_of_means": [min(means.values()), max(means.values())] if means else None,
                    "lowest_baseline": min(means, key=means.get) if means else None,
                    "highest_baseline": max(means, key=means.get) if means else None,
                    "asap_instances_with_late": sum(1 for r in rs if r["asap_late"] > 0),
                    "asap_late_jobs_total": sum(r["asap_late"] for r in rs),
                    "latest_start_instances_incomplete": sum(
                        1 for r in rs if r["latest_start_unscheduled"] > 0
                    ),
                    "random_complete_draws_min": min(r["random_complete_draws"] for r in rs),
                }
            )
    return cells


def check_against_exp_a(recs: list[dict], slack: float, section: str = "exp_c") -> dict:
    path = common.RESULTS / f"{exp_slack.OUTPUT[INSTANCES[section]]}.json"
    if not path.exists():
        return {"checked": False, "reason": f"results/{path.name} not found"}
    a = json.loads(path.read_text(encoding="utf-8"))
    by_key = {(r["window"], r["i"]): r for r in a["instances"] if r["slack"] == slack}
    compared = mismatched = 0
    for r in recs:
        other = by_key.get((r["window"], r["i"]))
        if other is None:
            continue
        for mode, m in r["modes"].items():
            compared += 1
            if m["carbon_g"] != other["modes"][mode]["cpsat"]["carbon_g"]:
                mismatched += 1
    return {"checked": True, "compared": compared, "mismatched": mismatched}


def main() -> int:
    ap = argparse.ArgumentParser(description="Experiment C (counterfactual baselines)")
    ap.add_argument("--section", default="exp_c", choices=tuple(OUTPUT))
    ap.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 2))
    ap.add_argument("--limit", type=int, help="instances per window (smoke runs only)")
    ap.add_argument("--out", help="output JSON (default: results/<section's name>.json)")
    ap.add_argument("--figures-only", action="store_true")
    args = ap.parse_args()
    section, sec_a = args.section, INSTANCES[args.section]
    out = Path(args.out) if args.out else common.RESULTS / f"{OUTPUT[section]}.json"

    if not args.figures_only:
        cfg = common.load_config()
        ea, ec = cfg[sec_a], cfg[section]
        n_inst = args.limit or ea["n_instances"]
        prov = common.provenance_multi(cfg, ea["windows"])
        tasks = [(w, i) for w in ea["windows"] for i in range(n_inst)]
        info = exp_slack.load_information(cfg, sec_a)
        print(f"{section}: {len(tasks)} instances, {args.workers} workers", flush=True)
        t0 = time.perf_counter()
        with Pool(args.workers, initializer=_init_worker, initargs=(cfg, section, info)) as pool:
            recs = pool.map(run_task, tasks, chunksize=1)
        print(f"  done in {time.perf_counter() - t0:.0f}s", flush=True)
        result = {
            "experiment": "C_baseline" if section == "exp_c" else section,
            "description": (
                "savings % = (baseline - CP-SAT) / baseline * 100 on actual CI, for three "
                "capacity-aware counterfactual baselines; same instances as "
                f"{sec_a} at {section}.slack"
            ),
            **prov,
            "finished_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "config": {sec_a: ea, section: ec, "solver": cfg["solver"], "seeds": cfg["seeds"]},
            "solver_params": SolverParams.from_config(cfg["solver"]).as_dict(),
            "run": {"workers": args.workers, "smoke": bool(args.limit), "os": sys.platform},
            "consistency_with_exp_a": check_against_exp_a(recs, ec["slack"], section),
            "cells": summarise(cfg, recs, section),
            "instances": recs,
        }
        common.write_json(out, result)
        print(f"wrote {out}")
        print(f"consistency with exp_a: {result['consistency_with_exp_a']}")

    if section != "exp_c":
        return 0
    import plots

    for f in plots.exp_c_figures(out, out.parent):
        print(f"wrote {f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
