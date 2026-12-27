"""Wiring and arithmetic of the heuristics experiment, on made-up carbon data."""

from __future__ import annotations

import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "experiments"), str(ROOT / "scripts")]

import common  # noqa: E402
import exp_crossover as XB  # noqa: E402
import exp_heuristics as XH  # noqa: E402
import make_summary as S  # noqa: E402

from src import data  # noqa: E402


def _rec(carbon, unscheduled=0):
    return {"carbon_g": carbon, "unscheduled": unscheduled}


def test_gaps_are_relative_to_each_heuristic_and_best_is_the_lowest():
    rec = {"greedy": _rec(100.0), "best_of_k": _rec(90.0), "local_search": _rec(80.0)}
    gaps, best = XH.compare(rec, _rec(72.0))
    assert best == "local_search"
    assert gaps == pytest.approx({"greedy": 28.0, "best_of_k": 20.0, "local_search": 10.0, "best": 10.0})


def test_incomplete_schedules_are_not_compared():
    # an incomplete schedule emits less because jobs are missing; it must never count as best
    rec = {"greedy": _rec(10.0, 3), "best_of_k": _rec(90.0), "local_search": _rec(20.0, 1)}
    gaps, best = XH.compare(rec, _rec(81.0))
    assert best == "best_of_k"
    assert gaps["greedy"] is gaps["local_search"] is None
    assert gaps["best"] == pytest.approx(10.0)
    assert XH.compare(rec, _rec(5.0, 2))[0]["best"] is None
    nothing = {h: _rec(1.0, 1) for h in XH.HEURISTICS}
    assert XH.compare(nothing, _rec(1.0)) == ({h: None for h in XH.COMPARATORS}, None)


@pytest.fixture
def small(monkeypatch):
    """A recorded Experiment B run on a small grid with made-up carbon intensity."""
    cfg = common.load_config()
    cfg["exp_b"].update(jobs=[4, 12], n_instances=3)
    n = 48 * 60
    ci = tuple(float(100 + (t * 37) % 101) for t in range(n))
    series = data.Series(datetime(2025, 12, 1, tzinfo=UTC), 30, ci, ci, (True,) * n)
    monkeypatch.setattr(common, "load_window", lambda cfg, window: series)
    XB._init_worker(cfg, "exp_b", "winter")
    tasks = XB.build_tasks(cfg["exp_b"], None)
    recorded = {r["key"]: r for r in map(XB.run_instance, tasks)}
    monkeypatch.setattr(XH, "_STATE", {})
    XH._init_worker(cfg, "exp_b", "winter", recorded)
    return cfg, tasks, recorded


def test_run_on_a_small_grid(small):
    cfg, tasks, recorded = small
    recs = [XH.run_instance(t) for t in tasks]
    for r in recs:
        ref = recorded[r["key"]]
        assert r["gap_pct"]["greedy"] == ref["gap_pct"]  # the pairing of Experiment B
        for h in ("best_of_k", "local_search"):
            assert r[h]["late"] == r[h]["capacity_violations"] == 0
            assert r[h]["unscheduled"] <= r["greedy"]["unscheduled"]
        if r["gap_pct"]["greedy"] is not None:
            assert r["gap_pct"]["best"] <= r["gap_pct"]["greedy"] + 1e-9
        if ref["cpsat"]["status"] == "OPTIMAL" and r["gap_pct"]["best"] is not None:
            assert r["gap_pct"]["best"] >= -1e-6
    cells, counts = XH.summarise(cfg, "exp_b_crossover", cfg["exp_b"], recs)
    again, _ = XH.summarise(cfg, "exp_b_crossover", cfg["exp_b"], recs)
    assert cells == again
    assert len(cells) == 2 * 3 * 3
    assert all(sum(c["best_is"].values()) <= c["n_instances"] == 3 for c in cells)
    run = {
        "source": "exp_b_crossover.json",
        "config": {"exp_heuristics": cfg["exp_heuristics"]},
        "counts_by_min_paired": counts,
        "cells": cells,
        **XH.hypotheses(cells, counts, cfg["analysis_bd"]["alpha"]),
    }
    text = "\n".join(S.heuristics_section([run]))
    assert text.count("\n| 4 |") == text.count("\n| 12 |") == 9
    assert "None" not in text


def test_a_changed_instance_stops_the_run(small):
    _, tasks, recorded = small
    recorded[XB.task_key(tasks[0])]["greedy"]["carbon_g"] += 1e-3
    with pytest.raises(RuntimeError, match="not the recorded one"):
        XH.run_instance(tasks[0])


def _cells(gap_best_met):
    out = []
    for n, met in zip((100, 250, 500), gap_best_met, strict=True):
        best = {"crossover": met, "p_holm": 0.001 if met else 0.9}
        out.append({"n_jobs": n, "contention": "high", "slack": "loose", "versus": {"best": best}})
    return out


@pytest.mark.parametrize("met,total", [((True, True, True), 3), ((True, False, True), 2), ((False,) * 3, 0)])
def test_hypotheses(met, total):
    counts = {"best": {"2": {"crossover": 4}}, "greedy": {"2": {"crossover": 5}}}
    h = XH.hypotheses(_cells(met), counts, 0.025)
    assert h == {"hypothesis_1": {"cells": 3, "met": total}, "hypothesis_2": {"met": True}}
    counts["best"]["2"]["crossover"] = 5
    assert XH.hypotheses(_cells(met), counts, 0.025)["hypothesis_2"]["met"] is False


def test_every_source_has_a_config_section_and_a_label():
    cfg = common.load_config()
    opt = cfg["exp_heuristics"]
    assert set(opt["sources"].values()) <= set(cfg)
    names = {XB.output_name(cfg[s], w) for s in opt["sources"].values() for w in cfg[s]["windows"]}
    assert set(opt["sources"]) == names <= set(S.RUN_LABEL)
