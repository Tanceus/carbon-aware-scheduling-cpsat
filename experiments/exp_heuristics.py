"""Stronger heuristics on the instances of Experiment B (docs/preregistration.md, section 3).

    python experiments/exp_heuristics.py --source exp_b_crossover [--workers K] [--fresh]

Rebuilds every instance of a recorded Experiment B run, runs best-of-k greedy and local
search on it (src/scheduler/heuristics.py) and compares the recorded CP-SAT schedule with
each heuristic and with the best one. CP-SAT is not run again. A rebuilt instance must
reproduce the recorded start slot, capacity and greedy result exactly, or the run stops.

Writes ``results/heuristics_<source>.json``. Finished instances are saved in results/tmp and
reused after an interruption, if the code is unchanged.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from multiprocessing import Pool
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import common  # noqa: E402
import exp_crossover as XB  # noqa: E402

from src import metrics as M  # noqa: E402
from src import seeds  # noqa: E402
from src.scheduler import greedy  # noqa: E402
from src.scheduler import heuristics as H  # noqa: E402

HEURISTICS = ("greedy", "best_of_k", "local_search")
COMPARATORS = (*HEURISTICS, "best")
_STATE: dict = {}


def gap_pct(heuristic: float | None, cpsat: float | None) -> float | None:
    """Carbon CP-SAT saves relative to the heuristic; None unless both placed every job."""
    if heuristic is None or cpsat is None:
        return None
    return (heuristic - cpsat) / heuristic * 100.0


def _record(schedule, ci_actual, wall_s: float) -> dict:
    return {
        "wall_s": wall_s,
        "unscheduled": M.infeasible_count(schedule),
        "late": M.deadline_violations(schedule),
        "capacity_violations": M.capacity_violations(schedule),
        "carbon_g": M.carbon_g(schedule, ci_actual),
    }


def compare(records: dict[str, dict], cpsat: dict) -> tuple[dict, str | None]:
    """Gap of CP-SAT to each heuristic and to the best one, and which one that is."""
    done = {h: r["carbon_g"] for h, r in records.items() if r["unscheduled"] == 0}
    best = min(HEURISTICS, key=lambda h: done.get(h, float("inf"))) if done else None
    c = cpsat["carbon_g"] if cpsat["unscheduled"] == 0 else None
    gaps = {h: gap_pct(done.get(h), c) for h in HEURISTICS}
    gaps["best"] = gap_pct(done.get(best), c)
    return gaps, best


def run_instance(task: tuple) -> dict:
    n, cl, cv, sl, sv, i = task
    cfg, section, ref = _STATE["cfg"], _STATE["section"], _STATE["recorded"][XB.task_key(task)]
    inst, ci_actual, meta = XB.build_instance(cfg, section, _STATE["series"], n, cv, sv, i)
    g = _record(greedy.schedule(inst), ci_actual, ref["greedy"]["wall_s"])
    if any(meta[k] != ref[k] for k in ("jobs_seed", "offset_slot", "capacity")) or g != ref["greedy"]:
        raise RuntimeError(f"instance {ref['key']} is not the recorded one")

    opt = cfg["exp_heuristics"]
    order_seed = seeds.derive_seed(cfg["seeds"]["base"], "exp_heuristics", "orders", n, i)
    t0 = time.perf_counter()
    bok = H.best_of_k(inst, order_seed, opt["k"])
    t1 = time.perf_counter()
    ls = H.local_search(inst, opt["max_moves"])
    t2 = time.perf_counter()
    records = {
        "greedy": g,
        "best_of_k": _record(bok, ci_actual, t1 - t0),
        "local_search": {
            **_record(ls.schedule, ci_actual, t2 - t1),
            "moves": ls.moves,
            "capped": ls.capped,
        },
    }
    gaps, best = compare(records, ref["cpsat"])
    return {
        "key": ref["key"],
        "n_jobs": n,
        "contention": cl,
        "slack": sl,
        "i": i,
        **records,
        "cpsat": {k: ref["cpsat"][k] for k in ("status", "unscheduled", "carbon_g", "wall_s")},
        "best": best,
        "gap_pct": gaps,
    }


def summarise(cfg: dict, source: str, sec: dict, recs: list[dict]) -> tuple[list[dict], dict]:
    """Cells with one gap per comparator; Holm's correction within one comparator and run."""
    an, opt = cfg["analysis_bd"], cfg["exp_heuristics"]
    cells = []
    for n in sec["jobs"]:
        for cl, cv in sec["contention"].items():
            for sl, sv in sec["slack"].items():
                rows = [r for r in recs if (r["n_jobs"], r["contention"], r["slack"]) == (n, cl, sl)]
                cell = {
                    "n_jobs": n,
                    "contention": cl,
                    "contention_target": cv,
                    "slack": sl,
                    "slack_ratio": sv,
                    "n_instances": len(rows),
                    "versus": {},
                }
                for h in COMPARATORS:
                    gaps = [r["gap_pct"][h] for r in rows if r["gap_pct"][h] is not None]
                    key = ("exp_heuristics", source, h, n, cl, sl)
                    ci = common.bootstrap_mean_ci(
                        gaps, common.seeds_bootstrap(cfg, *key), opt["bootstrap_resamples"]
                    )
                    p = None
                    if len(gaps) >= 2:
                        seed = common.seeds_bootstrap(cfg, "sign_flip", *key)
                        p = common.sign_flip_p(gaps, seed, an["exact_max_nonzero"], an["sign_flip_draws"])
                    cell["versus"][h] = {
                        "gap_pct": {
                            **ci,
                            "min": min(gaps) if gaps else None,
                            "max": max(gaps) if gaps else None,
                        },
                        "crossover": ci["lo"] is not None and ci["lo"] > 0,
                        "cpsat_worse": sum(1 for g in gaps if g < 0),
                        "p": p,
                        "p_holm": None,
                    }
                cell["incomplete"] = {h: sum(1 for r in rows if r[h]["unscheduled"] > 0) for h in HEURISTICS}
                cell["best_is"] = {h: sum(1 for r in rows if r["best"] == h) for h in HEURISTICS}
                cell["local_search_capped"] = sum(1 for r in rows if r["local_search"]["capped"])
                cell["wall_s"] = {
                    m: common.quantiles([r[m]["wall_s"] for r in rows]) for m in (*HEURISTICS, "cpsat")
                }
                cells.append(cell)
    counts = {}
    for h in COMPARATORS:
        family = [c["versus"][h] for c in cells if c["versus"][h]["p"] is not None]
        for v, adjusted in zip(family, common.holm([v["p"] for v in family]), strict=True):
            v["p_holm"] = adjusted
        counts[h] = {}
        for k in opt["crossover_min_paired"]:
            x = [v for v in family if v["crossover"] and v["gap_pct"]["n"] >= k]
            counts[h][str(k)] = {
                "crossover": len(x),
                "p_holm": sum(1 for v in x if v["p_holm"] <= an["alpha"]),
            }
        counts[h]["family_size"] = len(family)
    return cells, counts


def hypotheses(cells: list[dict], counts: dict, alpha: float) -> dict:
    """Section 3, hypotheses 1 and 2 for one run."""
    h1 = [c for c in cells if c["contention"] == "high" and c["slack"] == "loose" and c["n_jobs"] >= 100]
    met = [
        c
        for c in h1
        if c["versus"]["best"]["crossover"]
        and c["versus"]["best"]["p_holm"] is not None
        and c["versus"]["best"]["p_holm"] <= alpha
    ]
    return {
        "hypothesis_1": {"cells": len(h1), "met": len(met)},
        "hypothesis_2": {"met": counts["best"]["2"]["crossover"] < counts["greedy"]["2"]["crossover"]},
    }


def _init_worker(cfg: dict, section: str, window: str, recorded: dict) -> None:
    _STATE.update(cfg=cfg, section=section, series=common.load_window(cfg, window), recorded=recorded)


def main() -> int:
    cfg = common.load_config()
    opt = cfg["exp_heuristics"]
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--source", choices=list(opt["sources"]), required=True)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--fresh", action="store_true", help="ignore the checkpoint")
    args = ap.parse_args()

    section = opt["sources"][args.source]
    src = json.loads((common.RESULTS / f"{args.source}.json").read_text(encoding="utf-8"))
    sec, window = src["config"][section], src["window"]
    if sec != cfg[section]:
        raise SystemExit(f"{args.source}.json was made with other settings than config.yaml")
    recorded = {r["key"]: r for r in src["instances"]}
    tasks = XB.build_tasks(sec, None)
    if {XB.task_key(t) for t in tasks} != set(recorded):
        raise SystemExit(f"{args.source}.json does not hold the full grid")
    prov = common.provenance(cfg, window)
    stem = f"heuristics_{args.source}"
    with Pool(args.workers, initializer=_init_worker, initargs=(cfg, section, window, recorded)) as pool:
        partial = common.RESULTS / "tmp" / f"{stem}_partial.jsonl"
        done = XB.run_checkpointed(pool, run_instance, tasks, partial, prov["git"]["code_sha256"], args.fresh)
    recs = [done[r["key"]] for r in src["instances"]]
    cells, counts = summarise(cfg, args.source, sec, recs)
    out = common.RESULTS / f"{stem}.json"
    common.write_json(
        out,
        {
            "experiment": "heuristics",
            "source": f"{args.source}.json",
            "source_code_sha256": src["git"]["code_sha256"],
            "section": section,
            "window": window,
            "description": "gap% = (heuristic - cpsat) / heuristic * 100 on actual CI; best = lowest carbon",
            **prov,
            "config": {"exp_heuristics": opt, "analysis_bd": cfg["analysis_bd"], "seeds": cfg["seeds"]},
            "run": {
                "workers": args.workers,
                "wall_times_note": "greedy and CP-SAT times are those of the source run",
            },
            "counts_by_min_paired": counts,
            **hypotheses(cells, counts, cfg["analysis_bd"]["alpha"]),
            "cells": cells,
            "instances": recs,
        },
    )
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
