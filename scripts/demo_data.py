"""Sends two weeks of made-up shifts to a running server, so the dashboard has something to show.

    python scripts/demo_data.py http://127.0.0.1:8000 <token>
"""
from __future__ import annotations

import json
import math
import random
import sys
import urllib.request
import uuid
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

TZ = ZoneInfo("Europe/Warsaw")
LAT0, LON0 = 51.7592, 19.4560
MIN = 60_000


def post(base: str, token: str, body: dict) -> dict:
    req = urllib.request.Request(
        base.rstrip("/") + "/api/sync", data=json.dumps(body).encode(), method="POST",
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req) as r:
        return json.loads(r.read())


def drive(shift_id: str, t0: int, minutes: int, rnd: random.Random, start: tuple[float, float]):
    """Random walk through the city at 5-14 m/s, a fix every 5 s."""
    lat, lon = start
    heading = rnd.uniform(0, 2 * math.pi)
    pts = []
    for i in range(minutes * 12):
        speed = rnd.uniform(5, 14) if rnd.random() > 0.15 else 0.0
        heading += rnd.uniform(-0.3, 0.3)
        lat += speed * 5 * math.cos(heading) / 111_320
        lon += speed * 5 * math.sin(heading) / (111_320 * math.cos(math.radians(lat)))
        if abs(lat - LAT0) > 0.05 or abs(lon - LON0) > 0.08:     # stay in Łódź
            heading += math.pi
        pts.append({"id": str(uuid.uuid4()), "shift_id": shift_id, "ts": t0 + i * 5000,
                    "lat": lat, "lon": lon, "acc": rnd.uniform(3, 15), "speed": speed})
    return pts


def main(base: str, token: str, days: int = 14) -> None:
    rnd = random.Random(2026)
    today = date.today()
    for d in range(days, 0, -1):
        day = today - timedelta(days=d - 1)
        if rnd.random() < 0.2:
            continue                                  # day off
        hours = rnd.choice([4, 5, 6, 7])
        t0 = int(datetime.combine(day, datetime.min.time(), TZ).timestamp() * 1000) + 16 * 3_600_000
        sid = f"demo-{day.isoformat()}"
        rides, t = [], t0 + rnd.randint(5, 20) * MIN
        while t < t0 + (hours * 60 - 40) * MIN:
            pickup, trip = rnd.randint(3, 9), rnd.randint(8, 30)
            cancelled = rnd.random() < 0.06
            rides.append({
                "id": f"{sid}-{len(rides)}", "shift_id": sid, "accepted_at": t,
                "started_at": None if cancelled else t + pickup * MIN,
                "ended_at": t + (pickup if cancelled else pickup + trip) * MIN,
                "payout": None if cancelled else round(trip * rnd.uniform(0.9, 1.6) + 4, 2),
                "cancelled": cancelled,
            })
            t += (pickup + (0 if cancelled else trip) + rnd.randint(3, 15)) * MIN
        pts = drive(sid, t0, hours * 60, rnd, (LAT0, LON0))
        post(base, token, {"shifts": [{"id": sid, "started_at": t0, "ended_at": t0 + hours * 60 * MIN}],
                           "rides": rides})
        for i in range(0, len(pts), 5000):
            post(base, token, {"points": pts[i:i + 5000]})
        print(day, f"{len(rides)} kursów, {len(pts)} punktów")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
