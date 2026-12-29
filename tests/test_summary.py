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


def _committed():
    return (S.load(f"exp_{name}.json") for name in ("b_crossover", "a_slack", "c_baseline"))


def test_every_forecast_and_persistence_row_is_marked():
    b, a, c = _committed()
    texts = {"README": S.readme_block(b, a, c), "summary": S.exp_a_section(a) + S.exp_c_section(c)}
    for name, lines in texts.items():
        assert any("| oracle |" in x for x in lines), name
        rows = [x for x in lines if x.startswith(("| winter |", "| summer |", "- winter, ", "- summer, "))]
        modes = [x for x in rows if any(m in x for m in S.UNRELIABLE)]
        assert modes, name
        assert all(S.MARK in x for x in modes), name
        assert not any("⚠" in x for x in rows if x not in modes), name
    heads = [x for x in S.exp_a_section(a) if x.startswith("| slack |")]
    assert len(heads) == 2
    assert all(x.count("⚠ forecast:") == x.count("⚠ persistence:") == 2 for x in heads)
    assert not any("⚠ oracle" in x for x in heads)


def test_committed_readme_and_summary_are_up_to_date():
    b, a, c = _committed()
    assert "\n".join(S.readme_block(b, a, c)) in S.README.read_text(encoding="utf-8")
    summary = (S.RESULTS / "SUMMARY.md").read_text(encoding="utf-8")
    assert S.NOTE in summary.split("## Experiment B")[0]
    for section in (S.exp_b_section(b), S.exp_a_section(a), S.exp_c_section(c)):
        assert "\n".join(section) in summary
