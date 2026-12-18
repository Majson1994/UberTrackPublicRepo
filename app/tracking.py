"""Route tracking: GPS points -> kilometres, split into the three phases of a shift.

  wolne   - online, waiting or cruising, no ride assigned
  dojazd  - from "Przyjęty" to "Start kursu" (unpaid kilometres to the passenger)
  kurs    - from "Start kursu" to "Koniec"
"""
from __future__ import annotations

import math
from collections.abc import Iterable, Iterator

EARTH_R = 6_371_008.8

# GPS cleaning
MAX_ACC_M = 50.0        # ignore fixes worse than this
MAX_SPEED_MS = 55.0     # ~200 km/h, anything faster is a GPS jump
MIN_STEP_M = 5.0        # ignore micro steps
JITTER_M = 25.0         # when the car stands still, ignore moves shorter than this
SLOW_MS = 1.0
MAX_REJECTS = 4         # after this many rejected jumps in a row, trust the new position

PHASES = ("wolne", "dojazd", "kurs")


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_R * math.asin(min(1.0, math.sqrt(a)))


def clean_segments(points: Iterable[dict]) -> Iterator[tuple[dict, dict, float]]:
    """Yield (from, to, metres) for movements that look like real driving.

    `last` is the previous accepted fix (used to detect jumps), `anchor` is where the
    distance is measured from. The anchor moves only when the car really moved, so the
    jitter of a parked car does not add up to kilometres.
    """
    anchor = last = None
    rejects = 0
    for p in points:
        if p.get("acc") is not None and p["acc"] > MAX_ACC_M:
            continue
        if anchor is None:
            anchor = last = p
            continue
        dt = (p["ts"] - last["ts"]) / 1000.0
        if dt <= 0:
            continue
        if haversine_m(last["lat"], last["lon"], p["lat"], p["lon"]) / dt > MAX_SPEED_MS:
            rejects += 1
            if rejects > MAX_REJECTS:      # the old position was the outlier, start over here
                anchor = last = p
                rejects = 0
            continue
        rejects = 0
        last = p
        d = haversine_m(anchor["lat"], anchor["lon"], p["lat"], p["lon"])
        if d < MIN_STEP_M:
            continue
        slow = (
            anchor.get("speed") is not None and p.get("speed") is not None
            and anchor["speed"] < SLOW_MS and p["speed"] < SLOW_MS
        )
        if slow and d < JITTER_M:
            continue
        yield anchor, p, d
        anchor = p


def track_km(points: Iterable[dict]) -> float:
    return sum(d for _, _, d in clean_segments(points)) / 1000.0


def ride_intervals(ride: dict, shift_end: int) -> tuple[tuple[int, int], tuple[int, int] | None]:
    """(dojazd, kurs) time ranges of a ride. A ride cancelled before the start has no kurs part."""
    acc, st, en = ride["accepted_at"], ride["started_at"], ride["ended_at"]
    if st is None:
        return (acc, en if en is not None else shift_end), None
    return (acc, st), (st, en if en is not None else shift_end)


def phase_at(ts: int, intervals: list[tuple[str, tuple, tuple | None]]) -> tuple[str, str | None]:
    """Return (phase, ride_id) for a moment of the shift."""
    for ride_id, doj, kurs in intervals:
        if kurs is not None and kurs[0] <= ts <= kurs[1]:
            return "kurs", ride_id
        if doj[0] <= ts < doj[1]:
            return "dojazd", ride_id
    return "wolne", None


def split_km(points: list[dict], rides: list[dict], shift_end: int) -> dict:
    """Kilometres per phase for the whole shift and per ride.

    A segment belongs to the phase of its end point.
    """
    intervals = [(r["id"], *ride_intervals(r, shift_end)) for r in rides]
    total = dict.fromkeys(PHASES, 0.0)
    per_ride: dict[str, dict[str, float]] = {r["id"]: {"dojazd": 0.0, "kurs": 0.0} for r in rides}
    for _, cur, metres in clean_segments(points):
        phase, ride_id = phase_at(cur["ts"], intervals)
        total[phase] += metres / 1000.0
        if ride_id is not None:
            per_ride[ride_id][phase] += metres / 1000.0
    return {"total": total, "rides": per_ride}
