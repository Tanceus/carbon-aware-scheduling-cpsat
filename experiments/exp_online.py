"""Experiment F: rolling-horizon scheduling with trace arrivals (docs/preregistration.md, section 5).

    python experiments/exp_online.py --window summer_2023 [--workers K] [--fresh]

Jobs of one trace day arrive at their submission times. In every slot with waiting jobs a
policy plans all of them again, seeing only the jobs that have arrived and the forecast that
had been issued by then (src/online.py, src/issued.py). Its starts are scored on actual
intensity afterwards. Reference points: run immediately (src/scheduler/asap.py, which uses no
intensity and no knowledge of later jobs) and the offline oracle, CP-SAT with all jobs and the
actual intensity known in advance.

Writes ``results/exp_online_<window>.json``. Finished instances are saved in results/tmp and
reused after an interruption, if the code is unchanged.
"""

from __future__ import annotations

import argparse
import sys
import time
from dataclasses import replace
from multiprocessing import Pool
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import common  # noqa: E402
import exp_crossover as XB  # noqa: E402

from src import issued, online, seeds  # noqa: E402
from src import jobs as J  # noqa: E402
from src import metrics as M  # noqa: E402
from src import trace as T  # noqa: E402
from src.model import Schedule  # noqa: E402
from src.scheduler import asap, cpsat, greedy  # noqa: E402
from src.scheduler.params import SolverParams  # noqa: E402

POLICIES = ("greedy", "best_heuristic", "cpsat")
_STATE: dict = {}


class NotYetKnown(LookupError):
    """A forecast was asked for a decision slot without any usable forecast."""


def forecasts(known: list, offset: int) -> online.Forecast:
    """``forecast(now, horizon)`` for an instance that starts at slot ``offset`` of the window.

    ``known`` is the ``issued`` mode of ``issued.information``. Where the newest forecast is too
    old to be listed, the last usable one goes on being used, from its value for ``now``.
    """

    def forecast(now: int, horizon: int) -> tuple[float, ...]:
        for age in range(now + 1):
            values = known[offset + now - age]
            if values is not None:
                return issued.extend(values, horizon + age)[age:]
        raise NotYetKnown(f"no forecast at or before slot {offset + now}")

    return forecast


def build(cfg: dict, series, info: dict, window: str, n: int, contention: float, slack: float, i: int):
    """Instance ``i`` of a window and job count: same jobs, day and start in every cell."""
    ex, base = cfg["exp_online"], cfg["seeds"]["base"]
    jobs_seed = seeds.derive_seed(base, "exp_online", "jobs", n, i)
    offset_seed = seeds.derive_seed(base, "exp_online", "offset", window, n, i)

    def sample(ratio: float):
        return T.sample_jobs(common.trace_pool(), T.TraceSpec(n_jobs=n, slack_ratio=ratio), jobs_seed)

    longest = J.required_horizon(sample(max(ex["slack"].values()))[0], ex["tail_slots"])
    jobs, day = sample(slack)
    ok = [t for t in series.valid_starts(longest) if info["issued"][t] is not None]
    ok = T.aligned_starts(ok, series.slot_time, day)
    offset = ok[seeds.rand_int(seeds.rng(offset_seed), 0, len(ok) - 1)]
    ci_actual = series.actual[offset : offset + longest]
    inst = J.build_instance(jobs, ci_actual, contention, cfg["data"]["slot_minutes"])
    meta = {
        "jobs_seed": jobs_seed,
        "trace_day": day,
        "offset_slot": offset,
        "start_utc": series.slot_time(offset).strftime("%Y-%m-%dT%H:%MZ"),
        "horizon": longest,
        "capacity": inst.capacity["gpu"],
    }
    return inst, meta


def policy(cfg: dict, name: str, seed: int) -> online.Policy:
    ex = cfg["exp_online"]
    if name == "greedy":
        return online.greedy_policy
    if name == "best_heuristic":
        return online.best_heuristic_policy(seed, ex["k"], ex["max_moves"])
    params = SolverParams.from_config(cfg["solver"])
    return online.cpsat_policy(replace(params, max_deterministic_time=ex["replan_deterministic_time"]))


def _score(schedule: Schedule, ci_actual) -> dict:
    return {
        "unscheduled": M.infeasible_count(schedule),
        "late": M.deadline_violations(schedule),
        "capacity_violations": M.capacity_violations(schedule),
        "carbon_g": M.carbon_g(schedule, ci_actual) if schedule.is_complete else None,
    }


def run_instance(task: tuple) -> dict:
    window, n, cl, cv, sl, sv, i = task
    cfg = _STATE["cfg"]
    inst, meta = build(cfg, _STATE["series"], _STATE["info"], window, n, cv, sv, i)
    forecast = forecasts(_STATE["info"]["issued"], meta["offset_slot"])
    rec = {"key": task_key(task), "n_jobs": n, "contention": cl, "slack": sl, "i": i, **meta}
    rec["asap"] = _score(asap.schedule(inst), inst.ci)

    hint = greedy.schedule(inst)
    res = cpsat.solve(
        inst, SolverParams.from_config(cfg["solver"]), hint=hint.starts if hint.is_complete else None
    )
    rec["oracle"] = {
        **_score(res.schedule, inst.ci),
        "status": res.status,
        "objective_scaled": res.objective_scaled,
        "best_bound_scaled": res.best_bound_scaled,
        "wall_s": res.wall_time_s,
    }
    seed = seeds.derive_seed(cfg["seeds"]["base"], "exp_online", "orders", n, i)
    for name in POLICIES:
        # Only jobs, capacity and forecasts go in; the actual intensity does not.
        run = online.simulate(inst.jobs, inst.capacity, inst.slot_minutes, forecast, policy(cfg, name, seed))
        status: dict[str, int] = {}
        for r in run.replans:
            if r.plan.status:
                status[r.plan.status] = status.get(r.plan.status, 0) + 1
        rec[name] = {
            **_score(Schedule(name, inst, run.starts), inst.ci),
            "replans": len(run.replans),
            "incomplete_plans": sum(1 for r in run.replans if len(r.plan.starts) < r.jobs),
            "fallbacks": sum(1 for r in run.replans if r.plan.fallback),
            "status_counts": dict(sorted(status.items())),
            "replan_wall_s": [round(r.wall_s, 5) for r in run.replans],
        }
    return rec


def task_key(task: tuple) -> str:
    window, n, cl, _, sl, _, i = task
    return f"{window}|{n}|{cl}|{sl}|{i}"


def build_tasks(ex: dict, window: str, limit: int | None = None) -> list[tuple]:
    return [
        (window, n, cl, cv, sl, sv, i)
        for n in ex["jobs"]
        for cl, cv in ex["contention"].items()
        for sl, sv in ex["slack"].items()
        for i in range(limit or ex["n_instances"])
    ]


def percent(part: float | None, whole: float | None) -> float | None:
    return None if part is None or whole is None else part / whole * 100.0


def compare(rec: dict) -> dict:
    """Derived values of one instance, all in %."""
    a, o = rec["asap"]["carbon_g"], rec["oracle"]["carbon_g"]
    c = rec["cpsat"]["carbon_g"]
    return {
        "savings_pct": {
            **{p: percent(None if a is None else a - rec[p]["carbon_g"], a) for p in POLICIES},
            "oracle": percent(None if a is None or o is None else a - o, a),
        },
        "regret_pct": {p: percent(None if o is None else rec[p]["carbon_g"] - o, o) for p in POLICIES},
        "gap_pct": {
            p: percent(rec[p]["carbon_g"] - c, rec[p]["carbon_g"]) for p in ("greedy", "best_heuristic")
        },
    }


def summarise(cfg: dict, window: str, recs: list[dict]) -> list[dict]:
    ex, an, cells = cfg["exp_online"], cfg["analysis_bd"], []

    def stats(values, *key) -> dict:
        xs = [v for v in values if v is not None]
        out = common.bootstrap_mean_ci(
            xs, common.seeds_bootstrap(cfg, "exp_online", *key), ex["bootstrap_resamples"]
        )
        return {**out, "min": min(xs) if xs else None, "max": max(xs) if xs else None}

    for n in ex["jobs"]:
        for cl, cv in ex["contention"].items():
            for sl, sv in ex["slack"].items():
                rows = [r for r in recs if (r["n_jobs"], r["contention"], r["slack"]) == (n, cl, sl)]
                derived = [compare(r) for r in rows]
                key = (window, n, cl, sl)
                cell = {
                    "window": window,
                    "n_jobs": n,
                    "contention": cl,
                    "contention_target": cv,
                    "slack": sl,
                    "slack_ratio": sv,
                    "n_instances": len(rows),
                }
                for name, members in (
                    ("savings_pct", (*POLICIES, "oracle")),
                    ("regret_pct", POLICIES),
                    ("gap_pct", ("greedy", "best_heuristic")),
                ):
                    cell[name] = {m: stats([d[name][m] for d in derived], *key, name, m) for m in members}
                on_time = [
                    d["gap_pct"]["best_heuristic"]
                    for d, r in zip(derived, rows, strict=True)
                    if r["cpsat"]["late"] == r["best_heuristic"]["late"] == 0
                ]
                cell["gap_pct_no_misses"] = stats(on_time, *key, "gap_no_misses")
                gaps = [d["gap_pct"]["best_heuristic"] for d in derived]
                seed = common.seeds_bootstrap(cfg, "sign_flip", "exp_online", *key)
                cell["p"] = common.sign_flip_p(gaps, seed, an["exact_max_nonzero"], an["sign_flip_draws"])
                who = ("asap", "oracle", *POLICIES)
                cell["late_jobs"] = {m: sum(r[m]["late"] for r in rows) for m in who}
                cell["instances_with_late"] = {m: sum(1 for r in rows if r[m]["late"]) for m in who}
                cell["capacity_violations"] = {m: sum(r[m]["capacity_violations"] for r in rows) for m in who}
                cell["asap_incomplete"] = sum(1 for r in rows if r["asap"]["unscheduled"])
                cell["oracle_status"] = _count(r["oracle"]["status"] for r in rows)
                cell["replans"] = {
                    p: {
                        "n": sum(r[p]["replans"] for r in rows),
                        "incomplete_plans": sum(r[p]["incomplete_plans"] for r in rows),
                        "wall_s": common.quantiles([w for r in rows for w in r[p]["replan_wall_s"]]),
                    }
                    for p in POLICIES
                }
                cell["cpsat_replans"] = {
                    "fallbacks": sum(r["cpsat"]["fallbacks"] for r in rows),
                    "status": _count(
                        s for r in rows for s, k in r["cpsat"]["status_counts"].items() for _ in range(k)
                    ),
                }
                cells.append(cell)
    for cell, adjusted in zip(cells, common.holm([c["p"] for c in cells]), strict=True):
        cell["p_holm"] = adjusted  # one family per window
    return cells


def _count(items) -> dict[str, int]:
    out: dict[str, int] = {}
    for x in items:
        out[x] = out.get(x, 0) + 1
    return dict(sorted(out.items()))


def _init_worker(cfg: dict, window: str, info: dict) -> None:
    _STATE.update(cfg=cfg, series=common.load_window(cfg, window), info=info)


def main() -> int:
    cfg = common.load_config()
    ex = cfg["exp_online"]
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--window", choices=ex["windows"], required=True)
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--fresh", action="store_true", help="ignore the checkpoint")
    ap.add_argument("--limit", type=int, help="instances per cell (smoke runs only)")
    ap.add_argument("--out", help="output JSON (default: results/exp_online_<window>.json)")
    args = ap.parse_args()

    stem = f"exp_online_{args.window}"
    out = Path(args.out) if args.out else common.RESULTS / f"{stem}.json"
    prov = common.provenance(cfg, args.window)
    info = common.load_information(cfg, args.window, ex["max_age_slots"])
    tasks = build_tasks(ex, args.window, args.limit)
    print(f"{stem}: {len(tasks)} instances, {args.workers} workers", flush=True)
    t0 = time.perf_counter()
    with Pool(args.workers, initializer=_init_worker, initargs=(cfg, args.window, info)) as pool:
        partial = out.parent / "tmp" / f"{stem}_partial.jsonl"
        done = XB.run_checkpointed(
            pool, run_instance, tasks, partial, prov["git"]["code_sha256"], args.fresh, key=task_key
        )
    print(f"  done in {time.perf_counter() - t0:.0f}s", flush=True)
    recs = [done[task_key(t)] for t in tasks]
    cells = summarise(cfg, args.window, recs)
    for r in recs:  # the pooled quantiles are in the cells
        for p in POLICIES:
            r[p]["replan_wall_s"] = common.quantiles(r[p]["replan_wall_s"])
    common.write_json(
        out,
        {
            "experiment": "F_online",
            "window": args.window,
            "description": (
                "savings% vs run-immediately, regret% vs the offline oracle, gap% = (heuristic - cpsat) / "
                "heuristic * 100; planned on issued forecasts, scored on actual CI"
            ),
            **prov,
            "trace": common.trace_info(),
            "archive": {f.name: common.sha256_file(f) for f in common.issued_files()},
            "finished_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "config": {
                "exp_online": ex,
                "analysis_bd": cfg["analysis_bd"],
                "solver": cfg["solver"],
                "seeds": cfg["seeds"],
            },
            "solver_params": SolverParams.from_config(cfg["solver"]).as_dict(),
            "run": {"workers": args.workers, "smoke": bool(args.limit), "os": sys.platform},
            "cells": cells,
            "instances": recs,
        },
    )
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
