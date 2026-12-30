"""The generated summary and README block: formatting and marker replacement."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "experiments")]

import make_summary as S  # noqa: E402
import plots  # noqa: E402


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


# ---- Experiments F and G (invented values, to check rules and layout) -----------------


def _stat(mean: float, half: float = 0.5, n: int = 30) -> dict:
    return {"mean": mean, "lo": mean - half, "hi": mean + half, "n": n, "min": mean, "max": mean}


def _online_run(window: str, ahead: set) -> dict:
    who, cells = ("greedy", "best_heuristic", "cpsat"), []
    for n in (25, 100, 250):
        for cl, cv in (("med", 0.9), ("high", 1.3)):
            for sl, sv in (("med", 1.0), ("loose", 3.0)):
                win = (n, cl, sl) in ahead
                cells.append(
                    {
                        "window": window,
                        "n_jobs": n,
                        "contention": cl,
                        "contention_target": cv,
                        "slack": sl,
                        "slack_ratio": sv,
                        "savings_pct": {m: _stat(9.0) for m in (*who, "oracle")},
                        "regret_pct": {m: _stat(4.0) for m in who},
                        "gap_pct": {"greedy": _stat(2.0), "best_heuristic": _stat(1.0 if win else 0.1)},
                        "gap_pct_no_misses": _stat(1.0, n=7),
                        "p_holm": 0.001 if win else 0.9,
                        "late_jobs": dict.fromkeys(("asap", "oracle", *who), 3),
                        "instances_with_late": dict.fromkeys(("asap", "oracle", *who), 2),
                        "oracle_status": {"FEASIBLE": 1, "INFEASIBLE": 4, "OPTIMAL": 25},
                        "replans": {
                            m: {"n": 1234, "wall_s": {"median": 0.1, "p95": 0.2, "max": 0.3}} for m in who
                        },
                        "cpsat_replans": {"fallbacks": 5, "status": {"OPTIMAL": 1229, "INFEASIBLE": 5}},
                    }
                )
    instances = [
        {
            **{k: c[k] for k in ("n_jobs", "contention", "slack")},
            "asap": {"carbon_g": 2.0},
            "cpsat": {"carbon_g": 1.0 if c["slack"] == "loose" else 3.0},
            "oracle": {"status": "FEASIBLE" if c["n_jobs"] == 250 else "OPTIMAL"},
        }
        for c in cells
    ]
    return {
        "window": window,
        "cells": cells,
        "instances": instances,
        "config": {
            "analysis_bd": {"alpha": 0.025},
            "exp_online": {"n_instances": 30, "replan_deterministic_time": 1.0},
        },
        "git": {"code_sha256": "abc", "commit": "def"},
        "dataset": {"name": window, "first": "a", "last": "b", "n": 1, "sha256": "0" * 64},
    }


def test_online_verdict_follows_the_pre_registered_rule():
    both = {(100, "high", "loose"), (250, "high", "loose")}
    cases = (
        (both, both, "pays off", 4),
        (both, set(), "pays off in part", 2),
        ({(25, "med", "med")}, set(), "does not pay off", 0),
    )
    for a, b, word, met in cases:
        f = S.online_facts([_online_run("summer_2023", a), _online_run("winter_2023", b)])
        assert (f["word"], f["h2"]) == (word, (met, 4))
        assert f["h1"] == (24, 24) and f["h3"] == (len(a) + len(b), True)


def test_online_section_has_complete_rows(monkeypatch):
    monkeypatch.setattr(S, "dataset_line", lambda d: d["name"])
    lines = S.online_section([_online_run("summer_2023", set()), _online_run("winter_2023", set())])
    _assert_tables_are_rectangular(lines, tables=3, rows=72)
    text = "\n".join(lines)
    assert "**does not pay off**" in text
    assert "In 12 of 24 instances (0 of 4 in the cells" in text
    assert "stopped at its time limit in 2 of these 4 instances" in text


def _assert_tables_are_rectangular(lines: list[str], tables: int, rows: int) -> None:
    heads = [i for i, x in enumerate(lines) if x.startswith("|---")]
    assert len(heads) == tables
    width = 0
    for i, x in enumerate(lines):
        if i + 1 in heads:
            width = x.count("|")
        if x.startswith("|"):
            assert x.count("|") == width, x
    assert sum(x.startswith("|") for x in lines) == rows + 2 * tables


def _scaling_run(section: str, medians: list[float], limited: int) -> dict:
    cells, instances = [], []
    for n, m in zip((50, 100, 250, 500, 1000), medians, strict=True):
        cells.append(
            {
                "n_jobs": n,
                "n_instances": 30,
                "cpsat_status_counts": {"FEASIBLE": limited, "OPTIMAL": 28 - limited, "UNKNOWN": 2},
                "cpsat_wall_s": {"median": m, "p95": 2 * m},
                "greedy_wall_s": {"median": m / 1000, "p95": m / 500},
                "gap_pct": _stat(3.0)
                if n < 1000
                else {**_stat(0.0, n=0), "lo": None, "hi": None, "mean": None},
            }
        )
        for obj, bound in ((100, 100.0), (100, 98.0), (None, None)):
            status = {100.0: "OPTIMAL", 98.0: "FEASIBLE", None: "UNKNOWN"}[bound]
            solve = {"objective_scaled": obj, "bound_scaled": bound, "status": status}
            gap = {"OPTIMAL": 3.0, "FEASIBLE": -1.0, "UNKNOWN": None}[status]
            instances.append({"n_jobs": n, "cpsat": solve, "gap_pct": gap})
    return {
        "section": section,
        "cells": cells,
        "instances": instances,
        "run": {"workers": 4},
        "git": {"code_sha256": "abc", "commit": "def"},
    }


def test_scaling_section_verdicts_and_rows():
    up, down = [1.0, 2.0, 3.0, 4.0, 5.0], [1.0, 3.0, 2.0, 4.0, 5.0]
    lines = S.scaling_section(
        [_scaling_run("exp_scaling", up, 14), _scaling_run("exp_scaling_trace", down, 3)]
    )
    _assert_tables_are_rectangular(lines, tables=1, rows=10)
    text = "\n".join(lines)
    assert "Hypothesis (i), synthetic jobs: met." in text and "Hypothesis (i), trace jobs: not met." in text
    assert "Hypothesis (ii): met, 16 of 30" in text  # FEASIBLE and UNKNOWN both lack a proof
    assert "| synthetic | 50 | 1.00 | 2.00 |" in text
    assert (
        "5 of 10 pairs with synthetic jobs (5 of them stopped at the time limit; lowest gap -1.00 %)" in text
    )


def test_bound_gaps_skip_solves_without_a_schedule():
    rows = _scaling_run("exp_scaling", [1.0] * 5, 0)["instances"][:3]
    assert S.bound_gaps(rows) == [0.0, 2.0]


def test_scaling_figure_is_deterministic(tmp_path):
    files = []
    for k, name in enumerate(("exp_scaling", "exp_scaling_trace")):
        files.append(tmp_path / f"{name}.json")
        files[-1].write_text(json.dumps(_scaling_run(name, [2.0**i / (k + 1) for i in range(5)], 3)))
    first = plots.scaling_figure(files, tmp_path).read_bytes()
    assert plots.scaling_figure(files, tmp_path).read_bytes() == first


# ---- committed results: the fixed wording of the README must follow from them ------------


def test_trace_comparison_wording_matches_the_committed_results():
    f = S.trace_comparison(S.load("trace_vs_synthetic.json"))
    assert f["word"] == "replicates" and f["h1"] == {"met": 6, "cells": 6}
    assert f["smaller"] > 0 == f["larger"]  # "The gaps are smaller, though"
    for run in ("exp_b_trace", "exp_b_trace_summer"):
        r = S.load(f"{run}.json")
        assert len(r["instances"]) == 1350 and len(r["cells"]) == 45
        cells = {(c["n_jobs"], c["contention"], c["slack"]): c["gap_pct"]["mean"] for c in r["cells"]}
        for w, c in f["key"]:
            if w == S.TRACE_WINDOW[run]:
                g = [
                    x["gap_pct"]
                    for x in r["instances"]
                    if (x["n_jobs"], x["contention"], x["slack"]) == (c["n_jobs"], "high", "loose")
                    and x["gap_pct"] is not None
                ]
                assert c["trace_gap_pct"] == pytest.approx(sum(g) / len(g), abs=1e-9)
                assert cells[c["n_jobs"], "high", "loose"] == c["trace_gap_pct"]


def test_heuristics_wording_matches_the_committed_results():
    runs = [S.load(f"heuristics_{n}.json") for n in ("exp_b_crossover", "exp_b_crossover_summer")]
    runs += [S.load(f"heuristics_{n}.json") for n in ("exp_b_trace", "exp_b_trace_summer")]
    f = S.heuristics_facts(runs)
    assert (f["word"], f["met"], f["cells"]) == ("partly survives", 11, 12)
    for r in runs:
        source = S.load(r["source"])
        assert r["source_code_sha256"] == source["git"]["code_sha256"]
        for c in S.key_cells(r["cells"]):
            v = c["versus"]
            assert v["best"]["gap_pct"]["mean"] < v["greedy"]["gap_pct"]["mean"] / 2  # "by much less"


def test_ci_n_shows_the_pairs_only_where_some_are_missing():
    g = {"n": 29, "mean": 1.0, "lo": 0.5, "hi": 1.5}
    assert S.ci_n(g, 30) == "1.00 [0.50, 1.50] n=29"
    assert S.ci_n(g, 29) == "1.00 [0.50, 1.50]"
    assert S.ci_n(None, 30) == "n/a"


def test_payoff_table_counts_every_cell_once():
    payoff = json.loads((S.RESULTS / "payoff.json").read_text(encoding="utf-8"))
    rows = [x.strip("|").split("|") for x in S.payoff_lines(payoff) if x.startswith("|")][2:]
    assert len(rows) == len(payoff["runs"])
    for row in rows:
        cells, *classes = (int(x) for x in row[1:6])
        assert cells == sum(classes)


def test_the_longer_limit_is_driven_by_one_trace_instance():
    res = json.loads((S.RESULTS / "exp_b_trace_summer.json").read_text(encoding="utf-8"))
    x = S.long_limit_driver(res)
    change = x["top"]["gap_pct_long"] - x["top"]["gap_pct"]
    assert (x["cell"]["contention"], x["cell"]["slack"], x["n"]) == ("high", "loose", 9)
    # "almost entirely from one of its pairs"
    assert change / x["n"] > 0.9 * x["cell"]["gap_change_pp"]["mean"]
    assert S.long_limit_driver({"long_limit": None}) is None


def test_online_and_scaling_instances_worse_than_the_reference_are_counted():
    def row(cpsat, asap, oracle="OPTIMAL", n=100):
        return {
            "n_jobs": n,
            "contention": "high",
            "slack": "loose",
            "cpsat": {"carbon_g": cpsat},
            "asap": {"carbon_g": asap},
            "oracle": {"status": oracle},
        }

    runs = [{"instances": [row(2, 1), row(1, 2, "FEASIBLE"), row(2, 1, "FEASIBLE", n=25)]}]
    assert S.online_instance_facts(runs) == {
        "n": 3,
        "worse": 2,
        "key_n": 2,
        "key_worse": 1,
        "key_oracle_limited": 1,
    }
    gaps = [{"gap_pct": g, "cpsat": {"status": "FEASIBLE"}} for g in (1.0, -2.0, None)]
    text = S.negative_gap_text([{"section": "exp_scaling_trace", "instances": gaps}])
    assert "1 of 2 pairs with trace jobs (1 of them stopped at the time limit; lowest gap -2.00 %)" in text


def test_medium_slack_paragraph_follows_from_the_committed_cells():
    runs = [json.loads((S.RESULTS / f"heuristics_{n}.json").read_text(encoding="utf-8")) for n in S.RUN_LABEL
            if (S.RESULTS / f"heuristics_{n}.json").exists()]  # fmt: skip
    text = " ".join(S.readme_heuristics_medium(runs))
    trace = [c["versus"]["best"] for r in runs if "trace" in r["source"] for c in S.medium_cells(r["cells"])]
    assert len(trace) == 6
    means = [v["gap_pct"]["mean"] for v in trace]
    assert f"{min(means):.2f} to {max(means):.2f} % on trace jobs" in text
    for r in runs:
        for c in S.key_cells(r["cells"]):
            named = f"{c['local_search_capped']} of {c['n_instances']} ({S.RUN_LABEL[r['source'][:-5]]})"
            assert (named in text) == (c["local_search_capped"] > c["n_instances"] / 2)


def test_best_heuristic_is_the_lowest_complete_schedule():
    for n in ("exp_b_crossover", "exp_b_crossover_summer", "exp_b_trace", "exp_b_trace_summer"):
        for x in S.load(f"heuristics_{n}.json")["instances"]:
            names = ("greedy", "best_of_k", "local_search")  # carbon is recorded for incomplete ones too
            done = {h: x[h]["carbon_g"] for h in names if x[h]["unscheduled"] == 0}
            assert (x["best"] is None) == (not done)
            if done:
                assert done[x["best"]] == min(done.values())
                cp = x["cpsat"]["carbon_g"]
                if x["cpsat"]["unscheduled"] == 0:
                    gap = (done[x["best"]] - cp) / done[x["best"]] * 100
                    assert x["gap_pct"]["best"] == pytest.approx(gap, abs=1e-9)


def test_committed_online_cells_follow_from_the_instances():
    import exp_online as F

    runs = [S.load(f"exp_online_{w}.json") for w in ("summer_2023", "winter_2023")]
    for r in runs:
        assert len(r["instances"]) == 360 and len(r["cells"]) == 12
        for c in r["cells"]:
            key = (c["n_jobs"], c["contention"], c["slack"])
            rows = [x for x in r["instances"] if (x["n_jobs"], x["contention"], x["slack"]) == key]
            derived = [F.compare(x) for x in rows]
            for name in ("savings_pct", "regret_pct", "gap_pct"):
                for m, stat in c[name].items():
                    v = [d[name][m] for d in derived if d[name][m] is not None]
                    assert stat["n"] == len(v) and stat["mean"] == pytest.approx(sum(v) / len(v), abs=1e-9)
            for m in c["late_jobs"]:
                assert c["late_jobs"][m] == sum(x[m]["late"] for x in rows)
                assert c["capacity_violations"][m] == 0
            for x in rows:  # every online job ran, and no schedule beats a proven oracle on time
                assert all(x[p]["unscheduled"] == 0 for p in F.POLICIES)
                for p in F.POLICIES:
                    if x["oracle"]["status"] == "OPTIMAL" and x[p]["late"] == 0:
                        assert x[p]["carbon_g"] >= x["oracle"]["carbon_g"] * (1 - 1e-6)
    f = S.online_facts(runs)
    assert (f["word"], f["h1"], f["h2"], f["h3"]) == ("does not pay off", (24, 24), (0, 4), (0, True))


def test_committed_scaling_results_and_verdicts():
    runs = [S.load("exp_scaling.json"), S.load("exp_scaling_trace.json")]
    for r in runs:
        assert [c["n_jobs"] for c in r["cells"]] == [50, 100, 250, 500, 1000]
        assert len(r["instances"]) == 150 and r["run"]["workers"] <= 4
        for c in r["cells"]:
            g = [x["gap_pct"] for x in r["instances"] if x["n_jobs"] == c["n_jobs"]]
            g = [v for v in g if v is not None]
            assert c["gap_pct"]["mean"] == pytest.approx(sum(g) / len(g), abs=1e-9)
    text = "\n".join(S.scaling_section(runs))
    assert text.count(": met") == 3 and "not met" not in text


def test_edge_figure_is_drawn_the_same_twice(tmp_path):
    heur = [S.RESULTS / f"heuristics_{n}.json" for n in ("exp_b_crossover", "exp_b_trace_summer")]
    online = [S.RESULTS / "exp_online_winter_2023.json"]
    first = plots.edge_figure(heur, online, tmp_path).read_bytes()
    assert plots.edge_figure(heur, online, tmp_path).read_bytes() == first


def test_modes_that_use_later_information_are_marked():
    a, c = S.load("exp_a_slack.json"), S.load("exp_c_baseline.json")
    readme = S.README.read_text(encoding="utf-8").splitlines()
    for lines in (S.exp_a_section(a), S.exp_c_section(c), readme):
        rows = [x for x in lines if x.startswith(("| winter |", "| summer |", "- winter, ", "- summer, "))]
        late = [x for x in rows if any(m in x for m in S.LATE_MODES)]
        assert late and all("⚠" in x for x in late)
        assert not any("⚠" in x for x in rows if x not in late)
    heads = [x for x in S.exp_a_section(a) if x.startswith("| slack | oracle")]
    assert len(heads) == 2
    assert all(x.count("forecast ⚠:") == x.count("persistence ⚠:") == 2 for x in heads)
    summary = (S.RESULTS / "SUMMARY.md").read_text(encoding="utf-8").splitlines()
    for line in readme + summary:
        if line.startswith("|"):  # table lines: no cell names such a mode without the mark
            assert "| forecast |" not in line and "| persistence |" not in line
    assert S.LATE_MODES == plots.LATE_MODES and S.mode_label("issued") == "issued"
    for title in S.ISSUED_LABEL:  # the README table that names the modes in words
        heads = [x for x in readme if x.startswith("| jobs | window |") and S.ISSUED_LABEL[title] in x]
        assert len(heads) == 1 and f"| {S.mode_label(title)}: {S.ISSUED_LABEL[title]} |" in heads[0]


def _share_closed(name: str) -> dict:
    """Share of greedy's mean gap that the best heuristic closes, same instances, capacity short."""
    pairs: dict = {}
    for o in S.load(name)["instances"]:
        g = o["gap_pct"]
        if o["contention"] != "low" and None not in (g["greedy"], g["best"]):
            pairs.setdefault((o["slack"], o["contention"], o["n_jobs"]), []).append((g["greedy"], g["best"]))
    out = {}
    for key, v in pairs.items():
        greedy, best = (sum(x) for x in zip(*v, strict=True))
        if greedy > 0:
            out[key] = 1 - best / greedy
    return out


def test_plain_summary_at_the_top_of_the_readme_holds():
    top = S.README.read_text(encoding="utf-8").split("Status: research code")[0]
    assert "With loose slack, the best of three closes most of that gap" in top
    assert "with medium slack it closes less than half of it in some cells" in top
    names = ("exp_b_crossover", "exp_b_crossover_summer", "exp_b_trace", "exp_b_trace_summer")
    shares = [_share_closed(f"heuristics_{n}.json") for n in names]
    loose = [v for s in shares for k, v in s.items() if k[0] == "loose"]
    medium = [v for s in shares for k, v in s.items() if k[0] == "med" and k[2] >= 100]
    assert len(loose) == 40 and min(loose) > 0.5
    assert min(medium) < 0.5

    assert "greedy never placed every job there" in top
    cells: dict = {}
    for o in S.load("exp_b_crossover.json")["instances"]:
        cells.setdefault((o["slack"], o["contention"], o["n_jobs"]), []).append(o)
    hatched = {k: v for k, v in cells.items() if all(o["gap_pct"] is None for o in v)}
    assert hatched and all(o["greedy"]["unscheduled"] > 0 for v in hatched.values() for o in v)
    tight = [v for k, v in hatched.items() if k[0] == "tight"]
    assert tight
    for v in tight:  # "nearly all cases have no valid schedule at all"
        assert sum(o["cpsat"]["status"] == "INFEASIBLE" for o in v) >= 0.9 * len(v)
