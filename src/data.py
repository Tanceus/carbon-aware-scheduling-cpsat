"""Load fetched GB carbon-intensity CSVs into aligned per-slot arrays.

Missing-data policy (drop, never interpolate): a UTC day is *complete* only if
all of its slots are present with both a forecast and an actual value, and
every actual value is > 0 (a GB national average of 0 gCO2/kWh is not
physically plausible and is treated as missing). Slots in incomplete days are
marked invalid and never used by any experiment. Values are kept as returned.
Experiments draw instance start slots only from ``valid_starts``, so every
instance lies entirely inside complete days.

CI modes (``Series.ci(mode)``):

* ``oracle``: the API ``actual`` field;
* ``forecast``: the API ``forecast`` field, as returned by the API;
* ``persistence``: ``actual`` lagged by 24 h (48 slots at 30 min). Invalid
  when the slot 24 h earlier is invalid or outside the window.

The last two are not strictly causal for a plan made at an instance's first slot: the stored
forecast is the API's last version, and for slots more than 24 h ahead the lagged value is
from after the decision. ``src/issued.py`` has modes that hold only what was known.
"""

from __future__ import annotations

import csv
import math
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

MODES = ("oracle", "forecast", "persistence")
NAN = float("nan")


def parse_ts(ts: str) -> datetime:
    return datetime.strptime(ts, "%Y-%m-%dT%H:%MZ").replace(tzinfo=UTC)


def read_rows(path: str | Path) -> list[dict]:
    with Path(path).open(newline="", encoding="utf-8") as fh:
        return list(csv.DictReader(fh))


def _num(text: str | None) -> float:
    if text is None or text.strip() == "":
        return NAN
    return float(text)


@dataclass(frozen=True)
class Series:
    start: datetime
    slot_minutes: int
    forecast: tuple[float, ...]
    actual: tuple[float, ...]
    valid: tuple[bool, ...]  # slot lies in a complete day

    @property
    def n_slots(self) -> int:
        return len(self.actual)

    @property
    def slots_per_day(self) -> int:
        return (24 * 60) // self.slot_minutes

    @property
    def persistence(self) -> tuple[float, ...]:
        lag = self.slots_per_day
        return tuple(
            self.actual[t - lag] if t >= lag and self.valid[t - lag] else NAN for t in range(self.n_slots)
        )

    def ci(self, mode: str) -> tuple[float, ...]:
        if mode == "oracle":
            return self.actual
        if mode == "forecast":
            return self.forecast
        if mode == "persistence":
            return self.persistence
        raise ValueError(f"unknown CI mode {mode!r}; expected one of {MODES}")

    def slot_time(self, t: int) -> datetime:
        return self.start + timedelta(minutes=self.slot_minutes * t)

    def valid_starts(self, horizon: int, modes: tuple[str, ...] = ("oracle",)) -> list[int]:
        """Start slots ``s`` such that slots ``s .. s + horizon - 1`` are valid in every mode."""
        ok = list(self.valid)
        for mode in modes:
            values = self.ci(mode)
            ok = [a and not math.isnan(v) for a, v in zip(ok, values, strict=True)]
        out, run = [], 0
        for t, good in enumerate(ok):
            run = run + 1 if good else 0
            if run >= horizon:
                out.append(t - horizon + 1)
        return out


def align(rows: list[dict], start: datetime, end: datetime, slot_minutes: int = 30) -> Series:
    step = timedelta(minutes=slot_minutes)
    n = int((end - start) / step)
    forecast, actual = [NAN] * n, [NAN] * n
    for row in rows:
        idx = (parse_ts(row["from"]) - start) / step
        if idx != int(idx) or not (0 <= idx < n):
            continue
        forecast[int(idx)] = _num(row.get("forecast"))
        actual[int(idx)] = _num(row.get("actual"))
    per_day = (24 * 60) // slot_minutes
    valid = [False] * n
    for d0 in range(0, n, per_day):
        day = range(d0, min(d0 + per_day, n))
        complete = len(day) == per_day and all(
            not math.isnan(forecast[t]) and not math.isnan(actual[t]) and actual[t] > 0 for t in day
        )
        for t in day:
            valid[t] = complete
    return Series(start, slot_minutes, tuple(forecast), tuple(actual), tuple(valid))


def load(path: str | Path, start: str | datetime, end: str | datetime, slot_minutes: int = 30) -> Series:
    s = parse_ts(start) if isinstance(start, str) else start
    e = parse_ts(end) if isinstance(end, str) else end
    return align(read_rows(path), s, e, slot_minutes)


def quality_report(rows: list[dict], start: datetime, end: datetime, slot_minutes: int = 30) -> dict:
    series = align(rows, start, end, slot_minutes)
    n = series.n_slots
    present = {r["from"] for r in rows}
    missing_rows = sum(1 for t in range(n) if series.slot_time(t).strftime("%Y-%m-%dT%H:%MZ") not in present)
    per_day = series.slots_per_day
    days = n // per_day
    complete_days = sum(1 for d in range(days) if series.valid[d * per_day])
    return {
        "expected_slots": n,
        "rows_returned": len(rows),
        "missing_slots": missing_rows,
        "null_forecast": sum(1 for v in series.forecast if math.isnan(v)) - missing_rows,
        "null_actual": sum(1 for v in series.actual if math.isnan(v)) - missing_rows,
        "nonpositive_actual": sum(1 for v in series.actual if v <= 0),
        "days": days,
        "complete_days": complete_days,
        "dropped_days": days - complete_days,
        "valid_slots": sum(series.valid),
    }
