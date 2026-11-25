"""Data loader on the committed 7-day sample."""

from __future__ import annotations

import math
from pathlib import Path

from src import data

SAMPLE = Path(__file__).resolve().parents[1] / "data" / "sample" / "gb_sample.csv"
START, END = "2025-12-01T00:00Z", "2025-12-08T00:00Z"


def test_sample_loads_aligned_and_complete():
    s = data.load(SAMPLE, START, END)
    assert s.n_slots == 7 * 48
    assert all(s.valid)
    assert not any(math.isnan(v) for v in s.actual + s.forecast)
    rows = data.read_rows(SAMPLE)
    assert len(rows) <= 7 * 48
    first = rows[0]
    assert s.actual[0] == float(first["actual"]) and s.forecast[0] == float(first["forecast"])


def test_persistence_is_actual_lagged_24h():
    s = data.load(SAMPLE, START, END)
    p = s.persistence
    assert all(math.isnan(v) for v in p[:48])
    assert all(p[t] == s.actual[t - 48] for t in range(48, s.n_slots))
    assert s.ci("oracle") == s.actual and s.ci("forecast") == s.forecast


def test_valid_starts_respect_modes():
    s = data.load(SAMPLE, START, END)
    assert s.valid_starts(48) == list(range(0, s.n_slots - 48 + 1))
    assert s.valid_starts(48, ("persistence",))[0] == 48


def test_nonpositive_actual_drops_the_day_and_next_day_persistence():
    rows = data.read_rows(SAMPLE)
    for r in rows:
        if r["from"] == "2025-12-02T11:00Z":
            r["actual"] = "0"
    s = data.align(rows, data.parse_ts(START), data.parse_ts(END))
    assert [s.valid[d * 48] for d in range(7)] == [True, False, True, True, True, True, True]
    assert s.actual[48 + 22] == 0.0  # value kept as returned
    p = s.persistence
    assert all(math.isnan(p[t]) for t in range(2 * 48, 3 * 48))  # lag from the dropped day
    assert not math.isnan(p[3 * 48])
    q = data.quality_report(rows, data.parse_ts(START), data.parse_ts(END))
    assert q["nonpositive_actual"] == 1 and q["dropped_days"] == 1
    for st in s.valid_starts(48, ("oracle", "persistence")):
        assert all(s.valid[t] for t in range(st, st + 48))


def test_incomplete_day_is_dropped_not_interpolated():
    rows = [r for r in data.read_rows(SAMPLE) if r["from"] != "2025-12-03T10:00Z"]
    for r in rows:
        if r["from"] == "2025-12-05T00:00Z":
            r["actual"] = ""
    s = data.align(rows, data.parse_ts(START), data.parse_ts(END))
    day = lambda d: s.valid[d * 48]  # noqa: E731
    assert [day(d) for d in range(7)] == [True, True, False, True, False, True, True]
    assert math.isnan(s.actual[2 * 48 + 20])  # missing row stays missing
    q = data.quality_report(rows, data.parse_ts(START), data.parse_ts(END))
    assert q["missing_slots"] == 1 and q["null_actual"] == 1 and q["dropped_days"] == 2
    # no valid 48-slot window may touch a dropped day
    for st in s.valid_starts(48):
        assert all(s.valid[t] for t in range(st, st + 48))
