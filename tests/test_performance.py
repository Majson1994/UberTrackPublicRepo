"""Performance (W4). Times are measured on the test client, without the network."""
import statistics
import time

import pytest

from conftest import AUTH, MIN, line_points, ms

pytestmark = pytest.mark.perf


def fill_month(client):
    """30 days, one 8-hour shift a day, a fix every 5 s (172 830 points), 12 rides a day."""
    for d in range(30):
        day = f"2026-10-{d + 1:02d}"
        t0 = ms(f"{day}T16:00:00")
        sid = f"shift-{d}"
        rides = []
        for k in range(12):
            acc = t0 + (20 + k * 38) * MIN
            rides.append({"id": f"{sid}-r{k}", "shift_id": sid, "accepted_at": acc,
                          "started_at": acc + 6 * MIN, "ended_at": acc + 24 * MIN, "payout": 18.0 + k})
        pts = line_points(sid, t0, 8 * 60, speed_ms=8.0)
        client.post("/api/sync", json={"shifts": [{"id": sid, "started_at": t0, "ended_at": t0 + 480 * MIN}],
                                       "rides": rides}, headers=AUTH)
        for i in range(0, len(pts), 10_000):
            r = client.post("/api/sync", json={"points": pts[i:i + 10_000]}, headers=AUTH)
            assert r.status_code == 200


def test_sync_batch_time(client):
    pts = line_points("s", ms("2026-10-01T10:00:00"), 833)   # 10 000 points (~14 h of driving)
    t = time.perf_counter()
    r = client.post("/api/sync", json={"points": pts}, headers=AUTH)
    elapsed = time.perf_counter() - t
    print(f"\nsync 10 000 punktów: {elapsed * 1000:.0f} ms")
    assert r.status_code == 200 and elapsed < 2.0


def test_dashboard_month_time(client):
    fill_month(client)
    times = []
    for _ in range(5):
        t = time.perf_counter()
        r = client.get("/api/stats", params={"from": "2026-10-01", "to": "2026-10-30"}, headers=AUTH)
        times.append(time.perf_counter() - t)
        assert r.status_code == 200
    d = r.json()["totals"]
    med, worst = statistics.median(times) * 1000, max(times) * 1000
    print(f"\ndashboard 30 dni: mediana {med:.0f} ms, max {worst:.0f} ms")
    assert d["shifts"] == 30 and d["rides"] == 360
    assert max(times) < 3.0


def test_offer_check_p95(client):
    body = {"payout": 25, "pickup_km": 1.8, "trip_km": 7.5, "pickup_min": 4, "trip_min": 15}
    times = []
    for _ in range(200):
        t = time.perf_counter()
        client.post("/api/offer/check", json=body, headers=AUTH)
        times.append(time.perf_counter() - t)
    p95 = sorted(times)[int(len(times) * 0.95)]
    print(f"\nocena oferty: p95 {p95 * 1000:.1f} ms")
    assert p95 < 0.2
