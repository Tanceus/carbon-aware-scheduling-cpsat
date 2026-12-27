"""Carbon-intensity forecasts as they were issued, from an archive of API snapshots.

The NESO API overwrites its forecasts, so the ``forecast`` series of ``src/data.py`` holds
only the last revision. The archive (scripts/fetch_forecasts.py) stores what the API showed
about twice an hour: for each capture, a forecast for the following 48 hours.

Leakage rule: the archive labels a capture with the *start* of the half-hour in which it was
taken, so the real time can be almost one slot later. At the start of slot ``t`` only captures
labelled ``t - 1`` or earlier are certain to exist. ``latest`` enforces this.

Times are slot numbers: UTC seconds since 1970 divided by the slot length.

``information`` condenses the archive into what a scheduler could know at each slot of a data
window. It gives two CI modes next to those of ``src/data.py``; unlike those, both depend on
the slot at which the plan is made:

* ``issued``: the newest forecast that existed;
* ``last_day``: for each slot, the measured value at the same time of day on the newest
  earlier day for which one was visible, as it was shown then (values are published late and
  revised afterwards).

Both are read with ``extend``, which repeats the last known day where they end.
"""

from __future__ import annotations

import sqlite3
from bisect import bisect_right
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

SLOT_S = 1800
MARGIN_SLOTS = 1  # see the leakage rule
DAY = 24 * 3600 // SLOT_S
MODES = ("issued", "last_day")


def slot_of(ts: datetime) -> int:
    seconds = int(ts.timestamp())
    if seconds % SLOT_S:
        raise ValueError(f"{ts} is not on a slot boundary")
    return seconds // SLOT_S


@dataclass(frozen=True)
class Issued:
    """capture slot -> target slot -> forecast, split at the capture itself."""

    ahead: Mapping[int, Mapping[int, float]]  # targets at or after the capture
    behind: Mapping[int, Mapping[int, float]]  # targets already in the past (late revisions)
    # target slot -> (capture slot, measured value), in capture order, one entry per change
    measured: Mapping[int, Sequence[tuple[int, float]]] = field(default_factory=dict)
    captures: tuple[int, ...] = field(init=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "captures", tuple(sorted(self.ahead)))

    def latest(self, now: int) -> tuple[int, Mapping[int, float]] | None:
        """The newest capture that surely existed at the start of slot ``now``."""
        i = bisect_right(self.captures, now - MARGIN_SLOTS)
        return None if i == 0 else (self.captures[i - 1], self.ahead[self.captures[i - 1]])

    def measured_by(self, target: int, now: int) -> float | None:
        """The measured value of ``target`` as shown at the start of slot ``now``, if any was."""
        value = None
        for taken, v in self.measured.get(target, ()):
            if taken > now - MARGIN_SLOTS:
                break
            value = v
        return value


def load(paths: Iterable[Path], first: int | None = None, last: int | None = None) -> Issued:
    """Read archive files; ``first`` and ``last`` limit the captures (inclusive, to save memory)."""
    ahead: dict[int, dict[int, float]] = {}
    behind: dict[int, dict[int, float]] = {}
    measured: dict[int, list[tuple[int, float]]] = {}
    low = 0 if first is None else first * SLOT_S
    high = 2**62 if last is None else (last + 1) * SLOT_S - 1
    for path in sorted(paths):
        uri = f"file:{Path(path).resolve().as_posix()}?mode=ro&immutable=1"
        con = sqlite3.connect(uri, uri=True)
        try:
            rows = con.execute(
                "SELECT window_utc, capture_utc, forecast FROM national_intensity "
                "WHERE forecast IS NOT NULL AND capture_utc BETWEEN ? AND ? "
                "ORDER BY capture_utc, window_utc",
                (low, high),
            )
            for window, capture, value in rows:
                target, taken = window // SLOT_S, capture // SLOT_S
                side = ahead if target >= taken else behind
                side.setdefault(taken, {})[target] = float(value)
            rows = con.execute(
                "SELECT window_utc, capture_utc, actual FROM national_intensity "
                "WHERE actual IS NOT NULL AND capture_utc BETWEEN ? AND ? "
                "ORDER BY capture_utc, window_utc",
                (low, high),
            )
            for window, capture, value in rows:
                measured.setdefault(window // SLOT_S, []).append((capture // SLOT_S, float(value)))
        finally:
            con.close()
    for target, seen in measured.items():
        seen.sort()
        measured[target] = [x for i, x in enumerate(seen) if i == 0 or x[1] != seen[i - 1][1]]
    return Issued(ahead, behind, measured)


def information(archive: Issued, first: int, n_slots: int, max_age: int, max_days_back: int = 7) -> dict:
    """mode -> for each slot ``now`` of a window, the values known then for ``now, now + 1, ...``.

    An entry has at least one day of values, or is ``None``: no forecast at most ``max_age``
    slots old that covers a day, or a time of day not measured in the last ``max_days_back`` days.
    """
    out: dict[str, list[tuple[float, ...] | None]] = {mode: [] for mode in MODES}
    for now in range(first, first + n_slots):
        got, ahead = archive.latest(now), []
        if got is not None and now - got[0] <= max_age:
            while (value := got[1].get(now + len(ahead))) is not None:
                ahead.append(value)
        out["issued"].append(tuple(ahead) if len(ahead) >= DAY else None)
        day: list[float] = []
        for target in range(now, now + DAY):
            past = (archive.measured_by(target - DAY * k, now) for k in range(1, max_days_back + 1))
            value = next((v for v in past if v is not None), None)
            if value is None:
                break
            day.append(value)
        out["last_day"].append(tuple(day) if len(day) == DAY else None)
    return out


def extend(known: Sequence[float], horizon: int) -> tuple[float, ...]:
    """The first ``horizon`` values; after the end of ``known`` its last day repeats."""
    values = list(known[:horizon])
    while len(values) < horizon:
        values.append(values[-DAY])
    return tuple(values)
