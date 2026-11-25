"""Experiment summaries: crossover thresholds, status disclosure, greedy-failure rate,
ASAP deadline check, git provenance, and the README's test counts."""

from __future__ import annotations

import ast
import re
import subprocess
import sys
from pathlib import Path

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
