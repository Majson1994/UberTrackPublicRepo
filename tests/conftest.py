import math
import os
import uuid
from datetime import datetime

import pytest

os.environ["API_TOKEN"] = "test-token-1234567890"

TOKEN = os.environ["API_TOKEN"]
AUTH = {"Authorization": f"Bearer {TOKEN}"}
LAT0, LON0 = 51.7592, 19.4560          # Łódź, Piotrkowska
MIN = 60_000


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("DB_PATH", str(tmp_path / "test.db"))
    from fastapi.testclient import TestClient

    from app.main import app
    with TestClient(app) as c:
        yield c


def ms(local_iso: str) -> int:
    from app.stats import TZ
    return int(datetime.fromisoformat(local_iso).replace(tzinfo=TZ).timestamp() * 1000)


def line_points(shift_id, t0, minutes, speed_ms=10.0, every_s=5, start_m=0.0):
    """Car driving east at a constant speed, one fix every `every_s` seconds."""
    pts = []
    m_per_deg_lon = 111_320 * math.cos(math.radians(LAT0))
    n = int(minutes * 60 / every_s)
    for i in range(n + 1):
        dist = start_m + speed_ms * every_s * i
        pts.append({
            "id": str(uuid.uuid4()), "shift_id": shift_id, "ts": t0 + i * every_s * 1000,
            "lat": LAT0, "lon": LON0 + dist / m_per_deg_lon, "acc": 5.0, "speed": speed_ms,
        })
    return pts


def scenario(day="2026-11-05", shift_id="shift-1", payout=30.0):
    """One hour at 10 m/s (36 km). Ride: accepted at 0:10, start 0:15, end 0:30.

    Expected: wolne 40 min = 24 km, dojazd 5 min = 3 km, kurs 15 min = 9 km.
    """
    t0 = ms(f"{day}T19:00:00")
    ride = {"id": f"{shift_id}-ride", "shift_id": shift_id, "accepted_at": t0 + 10 * MIN,
            "started_at": t0 + 15 * MIN, "ended_at": t0 + 30 * MIN, "payout": payout}
    return {
        "shifts": [{"id": shift_id, "started_at": t0, "ended_at": t0 + 60 * MIN}],
        "rides": [ride],
        "points": line_points(shift_id, t0, 60),
    }
