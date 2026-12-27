"""Compare the API's stored forecast with the forecasts that were really issued.

Experiments A and C schedule on the ``forecast`` field that the NESO API returns for past slots.
This check asks when that value was published, using archived snapshots of the API (src/issued.py).
For each lead time it takes the newest forecast available that long before the slot and reports
its mean absolute error against the actual intensity, next to the error of the stored value on the
same slots. No scheduler is involved. Writes ``results/forecast_vintage.json``.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "experiments")]

import common  # noqa: E402

from src import issued  # noqa: E402

FOLDER = common.RAW / "gb_issued_forecasts"


def _errors(pairs: list[tuple[float, float, float]]) -> dict:
    """pairs of (archived value, stored value, actual)."""
    return {
        "slots": len(pairs),
        "mae_archived": common.mean(abs(v - a) for v, _, a in pairs),
        "mae_stored": common.mean(abs(f - a) for _, f, a in pairs),
        "stored_identical": sum(1 for v, f, _ in pairs if v == f),
    }


def compare(series, archive: issued.Issued, leads_h: list[int], max_age: int) -> dict:
    first = issued.slot_of(series.start)
    slots = {
        first + t: (series.forecast[t], series.actual[t])
        for t in range(len(series.actual))
        if series.valid[t]
    }
    per_hour = 3600 // issued.SLOT_S
    leads = []
    for h in leads_h:
        pairs = []
        for target, (f, a) in slots.items():
            now = target - h * per_hour
            got = archive.latest(now)
            if got is None or now - got[0] > max_age or target not in got[1]:
                continue
            pairs.append((got[1][target], f, a))
        leads.append({"lead_h": h, **_errors(pairs)})
    seen_after: dict[int, dict[int, float]] = {}
    for taken, values in archive.behind.items():
        for target, v in values.items():
            seen_after.setdefault(target, {})[taken] = v
    after = [(s[max(s)], *slots[t]) for t, s in seen_after.items() if t in slots]
    changed = [s for t, s in seen_after.items() if t in slots and len(s) >= 2]
    inside = [t for t in range(first, first + len(series.actual)) if archive.ahead.get(t)]
    return {
        "valid_slots": len(slots),
        "slots_with_capture": len(inside),
        "slots_in_window": len(series.actual),
        "by_lead": leads,
        "newest_value_seen_after_the_slot": _errors(after),
        "still_changing_after_the_slot": {
            "slots": len(changed),
            "changed": sum(1 for s in changed if len(set(s.values())) > 1),
        },
    }


def main() -> int:
    cfg = common.load_config()
    opt = cfg["forecast_vintage"]
    files = sorted(FOLDER.glob("national_*.sqlite"))
    if not files:
        raise SystemExit(f"no files in {FOLDER}; run: python scripts/fetch_forecasts.py")
    archive = issued.load(files)
    out = {
        "check": "stored API forecast against forecasts by issue time",
        "unit": "gCO2/kWh, mean absolute error against the actual intensity",
        **common.provenance_multi(cfg, opt["windows"]),
        "archive": {f.name: common.sha256_file(f) for f in files},
        "config": {"forecast_vintage": opt},
        "windows": {
            w: compare(common.load_window(cfg, w), archive, opt["leads_h"], opt["max_age_slots"])
            for w in opt["windows"]
        },
    }
    common.write_json(common.RESULTS / "forecast_vintage.json", out)
    print(f"wrote {common.RESULTS / 'forecast_vintage.json'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
