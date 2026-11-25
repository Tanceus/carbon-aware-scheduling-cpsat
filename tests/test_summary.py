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
