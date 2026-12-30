"""Secondary analyses of Experiments B and D: sign-flip test, Holm, solver carbon."""

from __future__ import annotations

import itertools
import json
import math
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "experiments"))

import analysis_bd as A  # noqa: E402
import common  # noqa: E402


def _brute_force_p(xs):
    obs = sum(xs)
    hits = [
        sum(s * x for s, x in zip(signs, xs, strict=True))
        for signs in itertools.product((1, -1), repeat=len(xs))
    ]
    return sum(h >= obs - 1e-9 for h in hits) / len(hits)


@pytest.mark.parametrize(
    "xs", [[1.0], [1.0, 2.0, 3.0], [3.0, -1.0, 2.0, 0.5], [-1.0, -2.0], [1.0, 1.0, -1.0, 2.5, 0.25]]
)
def test_sign_flip_matches_brute_force(xs):
    assert common.sign_flip_p(xs, seed=1) == _brute_force_p(xs)


def test_sign_flip_ignores_zeros_and_handles_empty_input():
    assert common.sign_flip_p([1.0, 0.0, 2.0, 0.0], 1) == common.sign_flip_p([1.0, 2.0], 1) == 0.25
    assert common.sign_flip_p([0.0, 0.0], 1) == 1.0
    assert common.sign_flip_p([], 1) is None


def test_few_positive_gaps_cannot_reach_significance():
    assert common.sign_flip_p([5.0, 6.0, 7.0], 1) == 1 / 8 > 0.025


def test_monte_carlo_branch_is_seeded_and_close_to_exact():
    xs = [0.9, -0.4, 1.3, 0.2, -0.7, 0.5, 1.1, -0.1, 0.3, 0.6]
    exact = common.sign_flip_p(xs, 1)
    mc = common.sign_flip_p(xs, 1, exact_max=5)
    assert mc == common.sign_flip_p(xs, 1, exact_max=5)
    assert abs(mc - exact) < 5 * math.sqrt(exact * (1 - exact) / 100_000)


def test_holm_textbook_example_and_order():
    # p = .01, .04, .03, .005 -> adjusted .03, .06, .06, .02
    assert common.holm([0.01, 0.04, 0.03, 0.005]) == pytest.approx([0.03, 0.06, 0.06, 0.02])
    assert common.holm([0.5, 0.9]) == [1.0, 1.0]
    assert common.holm([]) == []


def _row(saved, wall, greedy=1000.0, paired=True):
    return {
        "gap_pct": saved / greedy * 100 if paired else None,
        "greedy": {"carbon_g": greedy},
        "cpsat": {"carbon_g": greedy - saved, "wall_s": wall},
    }


def test_solver_grams_units():
    # one hour at 15 W = 0.015 kWh; at 200 g/kWh = 3 g
    assert A.solver_grams(3600.0, 15.0, 200.0) == pytest.approx(3.0)


def test_payoff_cell_classes_and_break_even():
    pays = A.payoff_cell([_row(50.0, 3600.0), _row(70.0, 3600.0)], 15.0, 200.0, 1, 200)
    assert pays["class"] == "pays"
    assert pays["net_g"]["mean"] == pytest.approx(57.0)
    assert pays["break_even_watts"] == pytest.approx(300.0)  # 120 g saved over 6 g of solver at 15 W
    loses = A.payoff_cell([_row(0.0, 3600.0), _row(0.0, 7200.0)], 15.0, 200.0, 1, 200)
    assert loses["class"] == "does not pay" and loses["break_even_watts"] is None
    mixed = A.payoff_cell([_row(50.0, 1.0), _row(-50.0, 1.0)], 15.0, 200.0, 1, 200)
    assert mixed["class"] == "unclear"


def test_unpaired_instances_count_for_time_but_not_for_grams():
    s = A.payoff_cell([_row(10.0, 1.0), _row(0.0, 99.0, paired=False)], 15.0, 200.0, 1, 200)
    assert (s["n_instances"], s["n_paired"], s["wall_s"]["max"]) == (2, 1, 99.0)
    assert s["class"] == "no data"  # one paired instance has no CI
    assert s["saved_g_mean"] == pytest.approx(10.0)


def _recorded(name):
    return json.loads((ROOT / "results" / name).read_text(encoding="utf-8"))


@pytest.mark.parametrize("name,section", A.sources())
def test_recorded_tests_follow_from_the_recorded_instances(name, section):
    want = _recorded("crossover_tests.json")["runs"][name]
    got = json.loads(
        json.dumps(A.crossover_tests(common.load_config(), name, section, _recorded(f"{name}.json")))
    )
    assert got == want
    for counts in want["counts_by_min_paired"].values():
        assert counts["crossover"] >= counts["p_unadjusted"] >= counts["p_holm"]


@pytest.mark.parametrize("name,section", A.sources())
def test_recorded_payoff_totals_follow_from_the_recorded_instances(name, section):
    run = _recorded("payoff.json")["runs"][name]
    res = _recorded(f"{name}.json")
    saved = [
        r["greedy"]["carbon_g"] - r["cpsat"]["carbon_g"] for r in res["instances"] if r["gap_pct"] is not None
    ]
    assert run["saved_g_total"] == pytest.approx(math.fsum(saved))
    assert sum(run["class_counts"].values()) == len(res["cells"]) == len(run["cells"])
    assert sum(c["n_paired"] for c in run["cells"]) == len(saved)


def test_bootstrap_difference_of_independent_means():
    a, b = [3.0, 4.0, 5.0, 4.0], [1.0, 2.0, 1.0, 2.0, 1.5]
    d = common.bootstrap_diff_ci(a, b, seed=3, resamples=4000)
    assert d["mean"] == pytest.approx(4.0 - 1.5)
    assert 0 < d["lo"] < d["mean"] < d["hi"]
    assert d == common.bootstrap_diff_ci(a, b, seed=3, resamples=4000)
    assert common.bootstrap_diff_ci(a, [1.0], seed=3)["lo"] is None
    assert common.bootstrap_diff_ci([], b, seed=3)["mean"] is None


@pytest.mark.parametrize(
    "met,verdict", [((3, 3), "replicates"), ((3, 0), "partly replicates"), ((0, 0), "does not replicate")]
)
def test_replication_wording_is_the_registered_one(met, verdict):
    windows = {str(i): {"hypothesis_1": {"cells": 3, "met": m}} for i, m in enumerate(met)}
    assert A.replication(windows) == verdict


def _trace_result(gap_high_loose, status="OPTIMAL"):
    """Two cells (high/loose and low/med) with ten paired instances each."""
    cells, rows = [], []
    for cont, slack, gap in (("high", "loose", gap_high_loose), ("low", "med", 0.0)):
        gaps = [gap * (1 + i / 100) for i in range(10)]
        lo = min(gaps)
        cells.append(
            {
                "n_jobs": 100,
                "contention": cont,
                "slack": slack,
                "crossover": lo > 0,
                "gap_pct": {"n": 10, "mean": common.mean(gaps), "lo": lo, "hi": max(gaps)},
            }
        )
        rows += [
            {"n_jobs": 100, "contention": cont, "slack": slack, "gap_pct": g, "cpsat": {"status": status}}
            for g in gaps
        ]
    return {
        "cells": cells,
        "instances": rows,
        "git": {"code_sha256": "x"},
        "window": "winter",
        "config": {"exp_b_trace": {"crossover_min_paired": [2, 10]}},
    }


def test_trace_hypotheses_are_evaluated_from_the_cells():
    cfg = common.load_config()
    synthetic = _trace_result(5.0)
    for gap, met in ((2.0, 1), (0.0, 0)):
        t = _trace_result(gap)
        tests = A.crossover_tests(cfg, "exp_b_trace", "exp_b_trace", t)
        w = A.trace_window(cfg, "exp_b_trace", t, synthetic, tests)
        assert w["hypothesis_1"] == {"cells": 1, "met": met}
        assert w["hypothesis_2"]["met"] == w["hypothesis_2"]["cells"] == 1
        assert w["hypothesis_3"] == {"proven_optimal_paired": 20, "worse_than_greedy": 0}
        assert w["cells"][0]["difference_pp"]["mean"] < 0
    t = _trace_result(-1.0)
    w = A.trace_window(cfg, "t", t, synthetic, A.crossover_tests(cfg, "t", "exp_b_trace", t))
    assert w["hypothesis_3"]["worse_than_greedy"] == 10
