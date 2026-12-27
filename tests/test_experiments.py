"""Experiment summaries: crossover thresholds, status disclosure, greedy-failure rate,
ASAP deadline check, git provenance, and the README's test counts."""

from __future__ import annotations

import ast
import re
import subprocess
import sys
from fractions import Fraction
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments"))
sys.path.insert(0, str(ROOT / "scripts"))

import common  # noqa: E402
import exp_crossover as XB  # noqa: E402
import make_summary as S  # noqa: E402


def _rec(gap=None, status="OPTIMAL", greedy_unscheduled=0, cpsat_unscheduled=0):
    def method(unscheduled, carbon):
        return {
            "unscheduled": unscheduled,
            "late": 0,
            "capacity_violations": 0,
            "carbon_g": carbon,
            "wall_s": 0.0,
        }

    return {
        "gap_pct": gap,
        "realised_contention": 1.0,
        "greedy": method(greedy_unscheduled, None if greedy_unscheduled else 100.0),
        "asap": method(0, 120.0),
        "cpsat": {
            **method(cpsat_unscheduled, None if cpsat_unscheduled else 95.0),
            "status": status,
            "det_time": 0.1,
        },
    }


def test_crossover_reported_under_every_min_paired_threshold():
    recs = [_rec(gap=1.0 + 0.1 * i) for i in range(12)]
    s = XB.cell_summary(recs, boot_seed=1, resamples=200, min_paired=(2, 10))
    assert s["crossover"] is True
    assert s["crossover_by_min_paired"] == {"2": True, "10": True}


def test_small_paired_cell_is_crossover_at_n2_only():
    recs = [_rec(gap=2.0 + 0.1 * i, status="FEASIBLE" if i < 2 else "OPTIMAL") for i in range(5)]
    recs += [_rec(gap=None, status="FEASIBLE", greedy_unscheduled=3) for _ in range(25)]
    s = XB.cell_summary(recs, boot_seed=1, resamples=200, min_paired=(2, 10))
    assert s["gap_pct"]["n"] == 5
    assert s["crossover_by_min_paired"] == {"2": True, "10": False}
    assert s["crossover"] is True  # the n >= 2 count is kept
    # status of the solves behind the gap only, not of the whole cell
    assert s["paired_cpsat_status_counts"] == {"FEASIBLE": 2, "OPTIMAL": 3}
    assert s["cpsat_status_counts"] == {"FEASIBLE": 27, "OPTIMAL": 3}
    assert s["greedy_incomplete_but_cpsat_found_schedule"] == 25
    assert s["greedy_incomplete_but_cpsat_found_schedule_pct"] == 25 / 30 * 100


def test_no_crossover_when_ci_reaches_zero_and_infeasible_is_not_a_greedy_failure():
    recs = [_rec(gap=g) for g in (0.0, 0.0, 0.0, 1.0)]
    recs.append(_rec(status="INFEASIBLE", greedy_unscheduled=2, cpsat_unscheduled=4))
    s = XB.cell_summary(recs, boot_seed=1, resamples=200, min_paired=(2, 10))
    assert s["crossover_by_min_paired"] == {"2": False, "10": False}
    assert s["greedy_incomplete_but_cpsat_found_schedule"] == 0
    assert s["greedy_incomplete_but_cpsat_found_schedule_pct"] == 0.0


def test_asap_verdict_states_both_outcomes_plainly():
    ok = S.asap_verdict(0, "all 420 Experiment A instances")
    assert "met every deadline" in ok and "no deadline-respecting ASAP variant is needed" in ok
    bad = S.asap_verdict(3, "all 60 Experiment C instances")
    assert "ran 3 jobs late" in bad and "breaks deadlines" in bad


def test_crossover_lines_disclose_optimal_and_feasible_counts():
    cell = {
        "n_jobs": 500,
        "contention": "high",
        "contention_target": 1.3,
        "slack": "loose",
        "slack_ratio": 3.0,
        "gap_pct": {"n": 30, "mean": 6.0, "lo": 5.0, "hi": 7.0},
        "paired_cpsat_status_counts": {"FEASIBLE": 27, "OPTIMAL": 3},
        "crossover_by_min_paired": {"2": True, "10": True},
    }
    no = {**cell, "crossover_by_min_paired": {"2": False, "10": False}}
    lines = S.crossover_lines({"config": {"exp_b": {"crossover_min_paired": [2, 10]}}, "cells": [cell, no]})
    assert len(lines) == 3  # header, rule, one crossover cell
    assert lines[2] == "| 500 | high (1.3) | loose (3) | 6.00 [5.00, 7.00] | 30 | 3 | 27 | yes | yes |"
    assert "lower bound" in S.FEASIBLE_NOTE


def test_git_dirty_flag_ignores_results(tmp_path, monkeypatch):
    def git(*args):
        subprocess.run(
            ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],
            cwd=tmp_path,
            check=True,
            capture_output=True,
        )

    git("init", "-q")
    (tmp_path / "experiments").mkdir()
    (tmp_path / "experiments" / "config.yaml").write_text("x: 1\n")  # part of the code fingerprint
    (tmp_path / "code.py").write_text("x = 1\n")
    git("add", ".")
    git("commit", "-q", "-m", "init")
    monkeypatch.setattr(common, "ROOT", tmp_path)
    assert common.git_info()["dirty"] is False
    (tmp_path / "results").mkdir()
    (tmp_path / "results" / "out.json").write_text("{}\n")
    assert common.git_info()["dirty"] is False
    (tmp_path / "code.py").write_text("x = 2\n")
    info = common.git_info()
    assert info["dirty"] is True and len(info["commit"]) == 40


def test_readme_states_current_test_counts(request):
    m = re.search(r"(\d+) test functions, (\d+) parametrized cases", (ROOT / "README.md").read_text("utf-8"))
    assert m, "README must state the test counts"
    files = sorted((ROOT / "tests").glob("test_*.py"))
    funcs = sum(
        1
        for f in files
        for node in ast.walk(ast.parse(f.read_text("utf-8")))
        if isinstance(node, ast.FunctionDef) and node.name.startswith("test_")
    )
    assert int(m.group(1)) == funcs
    # The case count can only be checked when this session collected the whole suite.
    opt = request.config.option
    collected = {Path(str(item.path)).name for item in request.session.items}
    if not opt.keyword and not opt.markexpr and collected == {f.name for f in files}:
        assert int(m.group(2)) == len(request.session.items)


def test_output_names_drop_the_suffix_for_the_first_window():
    sec = {"output": "exp_b_crossover", "figure_prefix": "fig_b", "windows": ["winter", "summer"]}
    assert XB.output_name(sec, "winter") == "exp_b_crossover"
    assert XB.output_name(sec, "summer") == "exp_b_crossover_summer"
    assert XB.figure_prefix(sec, "summer") == "fig_b_summer"


def test_long_limit_selects_only_mostly_feasible_cells_of_the_named_size():
    sec = {
        "long_limit": {
            "jobs": 500,
            "feasible_share_above": 0.5,
            "n_instances": 3,
            "max_deterministic_time": 300.0,
        }
    }

    def cell(n, feas, opt):
        return {
            "n_jobs": n,
            "contention": "high",
            "contention_target": 1.3,
            "slack": "loose",
            "slack_ratio": 3.0,
            "n_instances": feas + opt,
            "cpsat_status_counts": {"FEASIBLE": feas, "OPTIMAL": opt},
        }

    tasks = XB.long_limit_tasks(sec, [cell(500, 16, 14), cell(500, 15, 15), cell(250, 30, 0)], n_inst=30)
    assert tasks == [(500, "high", 1.3, "loose", 3.0, i, 300.0) for i in range(3)]
    assert XB.long_limit_tasks({}, [cell(500, 30, 0)], n_inst=30) == []


def test_long_limit_summary_pairs_gaps_at_both_limits():
    cfg = {"seeds": {"bootstrap": 1}, "exp_b": {"bootstrap_resamples": 200, "long_limit": {"jobs": 500}}}
    recs, longs = [], []
    for i, (c, c_long) in enumerate([(95.0, 90.0), (98.0, 98.0), (99.0, None)]):
        rec = _rec(gap=(100.0 - c), status="FEASIBLE")
        rec.update(key=f"500|high|loose|{i}", n_jobs=500, contention="high", slack="loose", i=i)
        rec["greedy"]["carbon_g"] = 100.0
        rec["cpsat"].update(carbon_g=c, objective_scaled=int(c * 1000), bound_scaled=None)
        recs.append(rec)
        longs.append(
            {
                "key": rec["key"],
                "cpsat": {
                    "status": "OPTIMAL" if c_long else "UNKNOWN",
                    "carbon_g": c_long,
                    "det_time": 1.0,
                    "objective_scaled": None if c_long is None else int(c_long * 1000),
                    "bound_scaled": None,
                },
            }
        )
    out = XB.long_limit_summary(cfg, "exp_b", recs, longs)
    (cell,) = out["cells"]
    assert cell["n_instances"] == 3 and cell["n_paired"] == 2
    assert cell["objective_improved"] == 1
    assert cell["gap_pct"]["mean"] == pytest.approx((5.0 + 2.0) / 2)
    assert cell["gap_pct_long"]["mean"] == pytest.approx((10.0 + 2.0) / 2)
    assert cell["gap_change_pp"]["mean"] == pytest.approx(2.5)
    assert cell["status_long_counts"] == {"OPTIMAL": 2, "UNKNOWN": 1}


def test_sensitivity_rescale_keeps_the_mean_and_shrinks_the_spread():
    import math

    import exp_sensitivity as XE

    vals = (100.0, 200.0, 300.0, float("nan"))
    assert XE.rescale(vals, 200.0, 1.0)[:3] == vals[:3]
    half = XE.rescale(vals, 200.0, 0.5)
    assert half[:3] == (150.0, 200.0, 250.0) and math.isnan(half[3])


def test_wiesner_facts_compare_within_capacity_schedules_with_cpsat():
    def r(cv, w, c):
        return {"cpsat": {"carbon_g": c}, "wiesner_ni": {"capacity_violations": cv, "carbon_g": w}}

    res = {
        "instances": [
            r(0, 10.0, 10.0),
            r(0, 9.0, 10.0),
            r(0, 11.0, 10.0),
            r(2, 5.0, 10.0),
            {"cpsat": {"carbon_g": None}, "wiesner_ni": {"capacity_violations": 0, "carbon_g": 1.0}},
        ]
    }
    assert S.wiesner_facts(res) == {"within": 3, "equal": 1, "lower": 1, "higher": 1}


def test_warm_output_names_get_the_warm_suffix():
    sec = {"output": "exp_d_scale", "figure_prefix": "fig_d", "windows": ["winter"]}
    assert XB.output_name(sec, "winter") == "exp_d_scale"
    assert XB.output_name(sec, "winter", warm=True) == "exp_d_scale_warm"
    assert XB.figure_prefix(sec, "winter", warm=True) == "fig_d_warm"


def test_greedy_hint_only_when_greedy_placed_every_job():
    from types import SimpleNamespace

    assert XB.greedy_hint(SimpleNamespace(is_complete=True, starts={"a": 3})) == {"a": 3}
    assert XB.greedy_hint(SimpleNamespace(is_complete=False, starts={"a": 3})) is None


def _warm_rec(obj, hint_obj, first):
    r = _rec(gap=1.0)
    r["cpsat"].update(
        objective_scaled=obj,
        hint_objective_scaled=hint_obj,
        first_solution_objective_scaled=first,
        incumbent_le_hint=None if obj is None else obj <= hint_obj,
    )
    return r


def test_cell_summary_counts_warm_start_facts_and_cold_cells_have_none():
    cold = XB.cell_summary([_rec(gap=1.0), _rec(gap=2.0)], 1, 200)
    assert "warm_start" not in cold
    recs = [_warm_rec(90, 100, 100), _warm_rec(100, 100, 100), _warm_rec(None, 100, None), _rec(gap=0.5)]
    w = XB.cell_summary(recs, 1, 200)["warm_start"]
    assert w == {
        "hinted": 3,
        "with_solution": 2,
        "first_solution_is_hint": 2,
        "incumbent_le_hint": 2,
        "incumbent_below_hint": 1,
    }


# Positive values whose exact sum, correctly rounded, differs from both versions of the
# built-in sum(): plain (Python 3.11) and compensated (3.12 and later).
SUM_SENSITIVE = [0.1, 0.4, 9000000000000000.0]


def _exact_mean(xs):
    return float(sum(map(Fraction, xs))) / len(xs)


def test_built_in_sum_would_miss_the_exact_mean():
    assert sum(SUM_SENSITIVE) / len(SUM_SENSITIVE) != _exact_mean(SUM_SENSITIVE)
    assert common.mean(SUM_SENSITIVE) == _exact_mean(SUM_SENSITIVE)
    assert common.mean(SUM_SENSITIVE[::-1]) == _exact_mean(SUM_SENSITIVE)
    assert common.mean([]) is None


def test_cell_averages_are_exact_on_every_python_version():
    recs = []
    for x in SUM_SENSITIVE:
        r = _rec(gap=1.0)
        r["realised_contention"] = x
        for m in ("cpsat", "greedy", "asap"):
            r[m]["carbon_g"] = x
        recs.append(r)
    s = XB.cell_summary(recs, 1, 10)
    want = _exact_mean(SUM_SENSITIVE)
    assert s["realised_contention_mean"] == want
    assert s["paired_mean_carbon_kg"] == {"cpsat": want / 1000, "greedy": want / 1000}
    assert [s["methods"][m]["mean_carbon_kg_complete"] for m in ("cpsat", "greedy", "asap")] == [
        want / 1000
    ] * 3


@pytest.mark.parametrize(
    "name", ["exp_b_crossover", "exp_b_crossover_summer", "exp_d_scale", "exp_d_scale_warm"]
)
def test_recorded_cell_averages_follow_from_the_recorded_instances(name):
    res = S.load(f"{name}.json")
    for cell in res["cells"]:
        key = ("n_jobs", "contention", "slack")
        recs = [r for r in res["instances"] if all(r[k] == cell[k] for k in key)]
        again = XB.cell_summary(recs, 1, 2)
        assert again["n_instances"] == cell["n_instances"]
        assert again["realised_contention_mean"] == cell["realised_contention_mean"]
        assert again["paired_mean_carbon_kg"] == cell["paired_mean_carbon_kg"]
        for m, stats in again["methods"].items():
            assert stats["mean_carbon_kg_complete"] == cell["methods"][m]["mean_carbon_kg_complete"]


class _InlinePool:
    """Stands in for multiprocessing.Pool; can stop after a number of tasks, like a crash."""

    def __init__(self, stop_after: int | None = None):
        self.stop_after, self.ran = stop_after, []

    def imap_unordered(self, fn, tasks):
        for k, t in enumerate(tasks):
            if k == self.stop_after:
                raise KeyboardInterrupt
            self.ran.append(XB.task_key(t))
            yield fn(t)


def test_checkpoint_resumes_after_a_crash_and_ignores_other_code(tmp_path):
    tasks = [(4, "low", 0.5, "med", 1.0, i) for i in range(5)]
    path = tmp_path / "x_partial.jsonl"

    def solve(t):
        return {"key": XB.task_key(t), "value": 0.1 * t[5]}

    with pytest.raises(KeyboardInterrupt):
        XB.run_checkpointed(_InlinePool(stop_after=3), solve, tasks, path, "code-a", fresh=False)
    with path.open("a", encoding="utf-8") as fh:
        fh.write('{"key": "4|low|med|3", "val')  # the machine stopped in the middle of a write
    pool = _InlinePool()
    done = XB.run_checkpointed(pool, solve, tasks, path, "code-a", fresh=False)
    assert pool.ran == [XB.task_key(t) for t in tasks[3:]]
    assert done == {XB.task_key(t): solve(t) for t in tasks}
    assert XB.read_checkpoint(path, "code-a") == done
    assert XB.read_checkpoint(path, "code-b") == {}  # results of other code are never reused
    pool = _InlinePool()
    XB.run_checkpointed(pool, solve, tasks, path, "code-a", fresh=True)
    assert len(pool.ran) == 5
