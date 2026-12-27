"""Carbon-intensity forecasts as they were issued, from an archive of API snapshots.

The NESO API overwrites its forecasts, so the ``forecast`` series of ``src/data.py`` holds
only the last revision. The archive (scripts/fetch_forecasts.py) stores what the API showed
about twice an hour: for each capture, a forecast for the following 48 hours.

Leakage rule: the archive labels a capture with the *start* of the half-hour in which it was
taken, so the real time can be almost one slot later. At the start of slot ``t`` only captures
labelled ``t - 1`` or earlier are certain to exist. ``latest`` enforces this.

Times are slot numbers: UTC seconds since 1970 divided by the slot length.
"""

from __future__ import annotations

import sqlite3
from bisect import bisect_right
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

SLOT_S = 1800
MARGIN_SLOTS = 1  # see the leakage rule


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
    captures: tuple[int, ...] = field(init=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "captures", tuple(sorted(self.ahead)))

    def latest(self, now: int) -> tuple[int, Mapping[int, float]] | None:
        """The newest capture that surely existed at the start of slot ``now``."""
        i = bisect_right(self.captures, now - MARGIN_SLOTS)
        return None if i == 0 else (self.captures[i - 1], self.ahead[self.captures[i - 1]])


def load(paths: Iterable[Path]) -> Issued:
    ahead: dict[int, dict[int, float]] = {}
    behind: dict[int, dict[int, float]] = {}
    for path in sorted(paths):
        uri = f"file:{Path(path).resolve().as_posix()}?mode=ro&immutable=1"
        con = sqlite3.connect(uri, uri=True)
        try:
            rows = con.execute(
                "SELECT window_utc, capture_utc, forecast FROM national_intensity "
                "WHERE forecast IS NOT NULL ORDER BY capture_utc, window_utc"
            )
            for window, capture, value in rows:
                target, taken = window // SLOT_S, capture // SLOT_S
                side = ahead if target >= taken else behind
                side.setdefault(taken, {})[target] = float(value)
        finally:
            con.close()
    return Issued(ahead, behind)
