"""The generated summary and README block: formatting and marker replacement."""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import make_summary as S  # noqa: E402


def test_ci_formatting():
    assert S.ci({"mean": 1.234, "lo": 0.5, "hi": 2.0}) == "1.23 [0.50, 2.00]"
    assert S.ci({"mean": 1.0, "lo": None, "hi": None}) == "1.00 (n<2)"
    assert S.ci({"mean": None}) == "n/a"
    assert S.ci(None) == "n/a"
    assert S.fmt(None) == "n/a" and S.fmt(3.14159, 3) == "3.142"


def test_readme_block_replaced_between_markers_only(tmp_path, monkeypatch):
    readme = tmp_path / "README.md"
    readme.write_text(f"intro\n\n{S.BEGIN}\nold numbers\n{S.END}\n\noutro\n", encoding="utf-8")
    monkeypatch.setattr(S, "README", readme)
    assert S.update_readme([S.BEGIN, "new block", S.END])
    text = readme.read_text(encoding="utf-8")
    assert text == f"intro\n\n{S.BEGIN}\nnew block\n{S.END}\n\noutro\n"
    assert "old numbers" not in text


def test_readme_without_markers_is_left_alone(tmp_path, monkeypatch):
    readme = tmp_path / "README.md"
    readme.write_text("no markers here\n", encoding="utf-8")
    monkeypatch.setattr(S, "README", readme)
    assert not S.update_readme([S.BEGIN, "x", S.END])
    assert readme.read_text(encoding="utf-8") == "no markers here\n"


def test_empty_results_give_pending_block():
    block = S.readme_block(None, None, None)
    assert block[0] == S.BEGIN and block[-1] == S.END
    assert any("PENDING" in line for line in block)


def test_tests_marker_replaced_and_results_block_kept(tmp_path, monkeypatch):
    readme = tmp_path / "README.md"
    readme.write_text(
        f"a {S.TESTS_BEGIN}1 test functions, 1 parametrized cases{S.TESTS_END}.\n{S.BEGIN}\nold\n{S.END}\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(S, "README", readme)
    assert S.update_readme([S.BEGIN, "new", S.END], {"test_functions": 46, "collected_cases": 887})
    text = readme.read_text(encoding="utf-8")
    assert f"a {S.TESTS_BEGIN}46 test functions, 887 parametrized cases{S.TESTS_END}." in text
    assert f"{S.BEGIN}\nnew\n{S.END}" in text and "old" not in text


def test_collected_count_parsed_from_pytest_output():
    sys.path.insert(0, str(ROOT / "scripts"))
    import count_tests as C

    assert C.parse_collected("tests/test_a.py::test_x\n\n887 tests collected in 5.2s\n") == 887
    assert C.parse_collected("1 test collected in 0.1s\n") == 1
    assert C.count_functions() >= 1


def _wcell(n, cont, slack, mean, n_paired, status, warm=None):
    c = {
        "n_jobs": n,
        "contention": cont,
        "contention_target": 1.3,
        "slack": slack,
        "slack_ratio": 3.0,
        "n_instances": 30,
        "gap_pct": {"mean": mean, "lo": mean - 1, "hi": mean + 1, "n": n_paired},
        "cpsat_status_counts": status,
    }
    if warm is not None:
        c["warm_start"] = warm
    return c


def test_warm_facts_sum_the_cells_and_cold_warm_rows_pair_cells():
    w1 = {
        "hinted": 3,
        "with_solution": 3,
        "first_solution_is_hint": 3,
        "incumbent_le_hint": 3,
        "incumbent_below_hint": 1,
    }
    w2 = {
        "hinted": 2,
        "with_solution": 2,
        "first_solution_is_hint": 2,
        "incumbent_le_hint": 2,
        "incumbent_below_hint": 2,
    }
    cold = {
        "cells": [
            _wcell(500, "high", "loose", 2.0, 30, {"FEASIBLE": 30}),
            _wcell(500, "med", "loose", 1.0, 29, {"OPTIMAL": 1, "FEASIBLE": 29}),
        ]
    }
    warm = {
        "cells": [
            _wcell(500, "high", "loose", 2.5, 30, {"FEASIBLE": 30}, w1),
            _wcell(500, "med", "loose", 1.5, 29, {"OPTIMAL": 2, "FEASIBLE": 28}, w2),
        ]
    }
    assert S.warm_facts(warm) == {
        "hinted": 5,
        "with_solution": 5,
        "first_solution_is_hint": 5,
        "incumbent_le_hint": 5,
        "incumbent_below_hint": 3,
    }
    rows = S.cold_warm_rows(cold, warm)
    assert rows[2].startswith(
        "| 500 | high (1.3) | loose (3) | 2.00 [1.00, 3.00] | 2.50 [1.50, 3.50] | 0 / 30 | 0 / 30 |"
    )
    assert "n=29" in rows[3] and rows[3].endswith("| 1 / 29 | 2 / 28 |")
    import pytest

    with pytest.raises(ValueError):
        S.cold_warm_rows(cold, {"cells": warm["cells"][::-1]})


def test_cold_warm_compare_counts_per_instance_and_unhinted():
    def inst(key, obj, hinted=True, status="FEASIBLE"):
        c = {"objective_scaled": obj, "status": status}
        if hinted:
            c["hint_objective_scaled"] = 100
        return {"key": key, "cpsat": c}

    cold = {
        "instances": [inst("a", 90, False), inst("b", 95, False), inst("c", 80, False), inst("d", 70, False)]
    }
    warm = {"instances": [inst("a", 85), inst("b", 97), inst("c", 80), inst("d", 70, hinted=False)]}
    assert S.cold_warm_compare(cold, warm) == {
        "both_solved": 4,
        "warm_lower": 1,
        "warm_higher": 1,
        "equal": 2,
        "unhinted": 1,
        "unhinted_same_as_cold": 1,
    }


def test_sections_accept_results_with_trace_jobs():
    """The trace results use other section names; same tables, other heading."""
    b, a = S.load("exp_b_crossover.json"), S.load("exp_a_slack.json")
    tb = {**b, "section": "exp_b_trace", "config": {**b["config"], "exp_b_trace": b["config"]["exp_b"]}}
    del tb["config"]["exp_b"]
    assert S.exp_b_section(tb, "## T")[1:] == S.exp_b_section(b)[1:]
    ta = {**a, "config": {"exp_a_trace": a["config"]["exp_a"]}}
    assert S.exp_a_section(ta, "## T")[1:] == S.exp_a_section(a)[1:]
