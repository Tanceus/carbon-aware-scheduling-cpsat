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


def _write_measured(path: Path, rows: list[tuple[int, int, int | None, int | None]]) -> Path:
    """rows of (target slot, capture slot, forecast, measured), relative to T0."""
    _write(path, [])
    con = sqlite3.connect(path)
    s = issued.SLOT_S
    con.executemany(
        "INSERT INTO national_intensity VALUES (?, ?, ?, ?)",
        [((T0 + w) * s, (T0 + k) * s, f, a) for w, k, f, a in rows],
    )
    con.commit()
    con.close()
    return path


def _archive_rows(days: int, late: int = 0, bump: int = 0) -> list[tuple[int, int, int, int | None]]:
    """A capture in every slot. Forecast = 1000 + capture. Measured values appear two slots late and
    change once, five slots later. ``bump`` alters everything in captures from slot ``late`` on."""
    rows = []
    for k in range(48 * days):
        extra = bump if k >= late else 0
        rows += [(w, k, 1000 + k + extra, None) for w in range(k, k + 60)]
        rows += [
            (w, k, 0, (w % 48) + (100 if k - w >= 7 else 0) + extra) for w in range(max(0, k - 60), k - 1)
        ]
    return rows


def test_measured_values_are_used_as_they_were_shown(tmp_path):
    got = issued.load([_write_measured(tmp_path / "a.sqlite", _archive_rows(3))])
    target = T0 + 10
    assert got.measured[target] == [(T0 + 12, 10.0), (T0 + 17, 110.0)]
    assert got.measured_by(target, T0 + 12) is None  # the capture may be taken after the slot began
    assert got.measured_by(target, T0 + 13) == 10.0
    assert got.measured_by(target, T0 + 17) == 10.0
    assert got.measured_by(target, T0 + 18) == 110.0


def test_information_holds_one_day_and_reaches_back_until_a_value_was_visible(tmp_path):
    archive = issued.load([_write_measured(tmp_path / "a.sqlite", _archive_rows(4))])
    info = issued.information(archive, T0, 48 * 4, max_age=6)
    now = 48 * 2 + 5
    assert info["issued"][0] is None and info["last_day"][20] is None
    # The capture before `now` covers 60 slots from its own label, so 59 from `now`.
    assert info["issued"][now] == (1000.0 + now - 1,) * 59
    # Yesterday's value at each time of day, as shown in the newest usable capture, now - 1.
    for j in range(48):
        target = now + j - 48
        visible = target + 2 <= now - 1
        revised = target + 7 <= now - 1 or not visible  # not visible: two days ago, long revised
        assert info["last_day"][now][j] == (now + j) % 48 + (100 if revised else 0)


def test_information_does_not_depend_on_anything_after_the_decision(tmp_path):
    """Leakage test: change every value captured in slot ``now`` or later; nothing known at
    ``now`` or before may change, and it must change afterwards (so the test can fail)."""
    now = 48 * 2 + 20
    a = issued.load([_write_measured(tmp_path / "a.sqlite", _archive_rows(4))])
    b = issued.load([_write_measured(tmp_path / "b.sqlite", _archive_rows(4, late=now, bump=500))])
    ia, ib = (issued.information(x, T0, 48 * 4, max_age=6) for x in (a, b))
    for mode in issued.MODES:
        assert ia[mode][: now + 1] == ib[mode][: now + 1]
        assert ia[mode][now] is not None
        assert ia[mode][now + 1] != ib[mode][now + 1]


def test_an_old_or_short_forecast_is_not_usable(tmp_path):
    rows = [(w, 0, 100, None) for w in range(80)] + [(w, 30, 100, None) for w in range(30, 70)]
    info = issued.information(issued.load([_write_measured(tmp_path / "a.sqlite", rows)]), T0, 40, 6)
    usable = [t for t, v in enumerate(info["issued"]) if v is not None]
    assert usable == [1, 2, 3, 4, 5, 6]  # then too old; the capture at 30 covers less than a day


def test_extend_repeats_the_last_known_day():
    known = tuple(float(v) for v in range(60))
    got = issued.extend(known, 150)
    assert got[:60] == known
    assert all(got[t] == got[t - 48] for t in range(60, 150))
    assert issued.extend(known, 10) == known[:10]


def test_load_can_be_limited_to_a_range_of_captures(tmp_path):
    path = _write_measured(tmp_path / "a.sqlite", _archive_rows(2))
    part = issued.load([path], T0 + 10, T0 + 20)
    assert part.captures == tuple(range(T0 + 10, T0 + 21))
    assert part.ahead[T0 + 15] == issued.load([path]).ahead[T0 + 15]


def test_experiment_modes_use_only_what_was_known(monkeypatch):
    """exp_slack plans with the information of the start slot and scores on the actual series."""
    import common
    import exp_slack as XA

    cfg = common.load_config()
    n = 48 * 14
    actual = tuple(100.0 + (t * 7) % 90 for t in range(n))
    series = data.Series(datetime(2023, 6, 1, tzinfo=UTC), 30, actual, actual, (True,) * n)
    info = {
        "issued": [None if t < 200 else tuple(1000.0 + t + k for k in range(50)) for t in range(n)],
        "last_day": [tuple(5000.0 + t + k for k in range(48)) for t in range(n)],
    }
    insts, ci_actual, meta = XA.build_instances(cfg, series, "summer_2023", 0, 5, "exp_a_issued", info)
    t0 = meta["offset_slot"]
    assert t0 >= 200  # earlier starts have no issued forecast
    h = meta["horizon"]
    assert insts["issued"].ci[:50] == info["issued"][t0]
    assert insts["issued"].ci == issued.extend(info["issued"][t0], h)
    assert insts["last_day"].ci == issued.extend(info["last_day"][t0], h)
    assert tuple(ci_actual) == actual[t0 : t0 + h]
    assert {tuple(sorted(x.capacity.items())) for x in insts.values()} == {
        tuple(sorted(insts["oracle"].capacity.items()))
    }


def test_paired_difference_is_taken_instance_by_instance():
    import common
    import exp_slack as XA

    cfg = common.load_config()
    cfg["exp_a_issued"] = {
        **cfg["exp_a_issued"],
        "windows": ["summer_2023"],
        "slack": [5],
        "methods": ["cpsat"],
        "bootstrap_resamples": 200,
    }

    def rec(i):
        v = {"oracle": 9.0, "forecast": 5.0 + i, "issued": 3.0 + i, "persistence": 2.0, "last_day": None}
        return {
            "window": "summer_2023",
            "slack": 5,
            "modes": {m: {"cpsat": {"savings_pct": x}} for m, x in v.items()},
        }

    got = {
        tuple(d["modes"]): d["difference_pp"]
        for d in XA.paired_differences(cfg, [rec(i) for i in range(4)], "exp_a_issued")
    }
    assert got["forecast", "issued"] == {"n": 4, "mean": 2.0, "lo": 2.0, "hi": 2.0}
    assert got["oracle", "issued"]["mean"] == 4.5
    assert got["persistence", "last_day"]["n"] == 0


# ---- committed results of section 4 of docs/preregistration.md --------------------------


@pytest.mark.parametrize("name", ["exp_a_issued", "exp_a_trace_issued"])
def test_committed_issued_cells_and_differences_follow_from_the_instances(name):
    r = S.load(f"{name}.json")
    pairs = 0
    for p in r["paired"]:
        rows = [x for x in r["instances"] if (x["window"], x["slack"]) == (p["window"], p["slack_ratio"])]
        both = [
            (x["modes"][p["modes"][0]][p["method"]], x["modes"][p["modes"][1]][p["method"]]) for x in rows
        ]
        d = [
            a["savings_pct"] - b["savings_pct"]
            for a, b in both
            if None not in (a["savings_pct"], b["savings_pct"])
        ]
        assert p["difference_pp"]["n"] == len(d) and p["difference_pp"]["mean"] == pytest.approx(
            sum(d) / len(d), abs=1e-9
        )
        pairs += 1
    assert pairs == len(r["paired"]) > 0
    for c in r["cells"]:
        rows = [x for x in r["instances"] if (x["window"], x["slack"]) == (c["window"], c["slack_ratio"])]
        s = [x["modes"][c["mode"]][c["method"]]["savings_pct"] for x in rows]
        s = [v for v in s if v is not None]
        assert c["savings_pct"]["mean"] == pytest.approx(sum(s) / len(s), abs=1e-9)


def test_committed_issued_verdict_is_what_the_readme_says():
    f = S.issued_facts(S.load("exp_a_issued.json"), S.load("exp_a_trace_issued.json"))
    assert len(f["cases"]) == 4
    readme = (S.ROOT / "README.md").read_text(encoding="utf-8")
    assert f"rows of Experiments A and C are {f['word']}." in readme
    assert f["word"] == "optimistic"  # the README's limitations section uses this word


@pytest.mark.parametrize(
    ("above", "word"),
    [
        (4, "optimistic"),
        (3, "partly optimistic"),
        (1, "partly optimistic"),
        (0, "not shown to be optimistic"),
    ],
)
def test_issued_verdict_follows_the_pre_registered_rule(above, word, monkeypatch):
    results = S.load("exp_a_issued.json"), S.load("exp_a_trace_issued.json")
    calls = iter(range(4))
    monkeypatch.setattr(
        S, "paired_cell", lambda *a: {"mean": 1.0, "lo": 0.1 if next(calls) < above else -0.1, "hi": 2.0}
    )
    f = S.issued_facts(*results)
    assert (f["h1_met"], f["word"]) == (above, word)
