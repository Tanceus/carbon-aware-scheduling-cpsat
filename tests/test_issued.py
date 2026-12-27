"""Archived forecasts by issue time: loading, the leakage rule, and the vintage check."""

from __future__ import annotations

import sqlite3
import sys
from datetime import UTC, datetime
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "experiments")]

import check_forecast_vintage as V  # noqa: E402
import make_summary as S  # noqa: E402

from src import data, issued  # noqa: E402

T0 = issued.slot_of(datetime(2023, 6, 1, tzinfo=UTC))


def _write(path: Path, rows: list[tuple[int, int, int | None]]) -> Path:
    """rows of (target slot, capture slot, forecast), relative to T0."""
    con = sqlite3.connect(path)
    con.execute(
        "CREATE TABLE national_intensity (window_utc INTEGER, capture_utc INTEGER, forecast INTEGER, "
        "actual INTEGER, PRIMARY KEY (window_utc, capture_utc)) WITHOUT ROWID"
    )
    s = issued.SLOT_S
    con.executemany(
        "INSERT INTO national_intensity VALUES (?, ?, ?, NULL)",
        [((T0 + w) * s, (T0 + k) * s, f) for w, k, f in rows],
    )
    con.commit()
    con.close()
    return path


def test_load_splits_at_the_capture_and_merges_files(tmp_path):
    a = _write(tmp_path / "a.sqlite", [(0, 0, 10), (1, 0, 11), (0, 1, 12), (2, 0, None)])
    b = _write(tmp_path / "b.sqlite", [(48, 0, 20)])
    got = issued.load([a, b])
    assert got.captures == (T0,)  # capture 1 holds only a past target
    assert got.ahead[T0] == {T0: 10.0, T0 + 1: 11.0, T0 + 48: 20.0}
    assert got.behind[T0 + 1] == {T0: 12.0}


def test_a_capture_is_usable_only_one_slot_after_its_label(tmp_path):
    rows = [(w, k, 100 + k) for k in (0, 1, 5) for w in range(k, k + 10)]
    got = issued.load([_write(tmp_path / "a.sqlite", rows)])
    assert got.latest(T0) is None  # taken some time during slot 0
    assert [got.latest(T0 + t)[0] - T0 for t in (1, 2, 5, 6, 50)] == [0, 1, 1, 5, 5]
    for t in range(1, 60):
        assert got.latest(T0 + t)[0] < T0 + t


def test_slot_boundaries_are_checked():
    with pytest.raises(ValueError, match="slot boundary"):
        issued.slot_of(datetime(2023, 6, 1, 0, 10, tzinfo=UTC))


def test_vintage_check_tells_late_values_from_issued_ones(tmp_path):
    """The stored value equals what is seen after the slot, not what was issued before it."""
    n = 48 * 4
    actual = tuple(100.0 + t % 7 for t in range(n))
    stored = tuple(a + 1 for a in actual)
    series = data.Series(datetime(2023, 6, 1, tzinfo=UTC), 30, stored, actual, (True,) * n)
    rows = [(w, k, int(actual[w]) + 9) for k in range(n) for w in range(k, min(k + 96, n))]
    rows += [(w, k, int(stored[w])) for k in range(n) for w in range(max(0, k - 48), k)]
    out = V.compare(series, issued.load([_write(tmp_path / "a.sqlite", rows)]), [1, 24], 6)
    assert out["slots_with_capture"] == out["valid_slots"] == n
    for lead in out["by_lead"]:
        assert lead["slots"] == n - 2 * lead["lead_h"] - issued.MARGIN_SLOTS
        assert (lead["mae_archived"], lead["mae_stored"], lead["stored_identical"]) == (9.0, 1.0, 0)
    after = out["newest_value_seen_after_the_slot"]
    assert after["slots"] == after["stored_identical"] == n - 1
    assert out["still_changing_after_the_slot"] == {"slots": n - 2, "changed": 0}


def test_an_old_capture_is_not_used(tmp_path):
    n = 48
    series = data.Series(datetime(2023, 6, 1, tzinfo=UTC), 30, (100.0,) * n, (100.0,) * n, (True,) * n)
    path = _write(tmp_path / "a.sqlite", [(w, 0, 100) for w in range(n)])
    lead = V.compare(series, issued.load([path]), [1], 6)["by_lead"][0]
    assert lead["slots"] == 6  # decisions at slots 1 to 6 only


def test_committed_check_and_its_summary():
    r = S.load("forecast_vintage.json")
    assert set(r["windows"]) == set(r["config"]["forecast_vintage"]["windows"])
    text = "\n".join(S.forecast_vintage_section(r))
    assert "None" not in text
    for w in r["windows"].values():
        a = w["newest_value_seen_after_the_slot"]
        assert a["stored_identical"] == a["slots"] > 0
