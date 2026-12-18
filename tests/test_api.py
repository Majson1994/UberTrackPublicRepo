"""Integration tests through the REST API (W2-W5)."""
import pytest

from app.db import DEFAULT_SETTINGS
from app.profit import cost_per_km

from conftest import AUTH, MIN, line_points, ms, scenario

DAY = {"from": "2026-11-05", "to": "2026-11-05"}


def stats(client, **params):
    r = client.get("/api/stats", params=params or DAY, headers=AUTH)
    assert r.status_code == 200, r.text
    return r.json()


# ---------------------------------------------------------------- security

def test_health_is_public(client):
    assert client.get("/api/health").json() == {"ok": True}


@pytest.mark.parametrize("method, url", [
    ("post", "/api/sync"), ("get", "/api/stats"), ("post", "/api/offer/check"),
    ("get", "/api/settings"), ("put", "/api/settings"),
])
def test_endpoints_need_token(client, method, url):
    assert getattr(client, method)(url).status_code == 401
    bad = {"Authorization": "Bearer wrong-token-1234567890"}
    assert getattr(client, method)(url, headers=bad).status_code == 401


def test_token_without_bearer_prefix_rejected(client):
    from conftest import TOKEN
    assert client.get("/api/stats", headers={"Authorization": TOKEN}).status_code == 401


# ---------------------------------------------------------------- tracking + dashboard

def test_sync_and_dashboard(client):
    r = client.post("/api/sync", json=scenario(), headers=AUTH)
    assert r.status_code == 200
    assert r.json()["points_new"] == 721

    t = stats(client)["totals"]
    assert t["shifts"] == 1 and t["rides"] == 1 and t["cancelled"] == 0
    assert t["hours"] == 1.0
    assert t["km"]["wolne"] == pytest.approx(24.0, rel=0.02)
    assert t["km"]["dojazd"] == pytest.approx(3.0, rel=0.02)
    assert t["km"]["kurs"] == pytest.approx(9.0, rel=0.02)
    assert t["km_total"] == pytest.approx(36.0, rel=0.02)
    assert t["revenue"] == 30.0
    expected_cost = t["km_total"] * cost_per_km(DEFAULT_SETTINGS)
    assert t["cost"] == pytest.approx(expected_cost, abs=0.01)
    assert t["profit"] == pytest.approx(30.0 - expected_cost, abs=0.01)
    assert t["profit_per_hour"] == pytest.approx(t["profit"], abs=0.01)   # exactly one hour
    assert t["empty_km_share"] == pytest.approx(0.75, abs=0.01)           # 27 of 36 km without a passenger


def test_ride_row_has_grade(client):
    client.post("/api/sync", json=scenario(), headers=AUTH)
    ride = stats(client)["shifts"][0]["rides"][0]
    # 30 zł for ~12 km and 20 min: 2,33 zł/km, ~66 zł/h
    assert ride["km_dojazd"] + ride["km_kurs"] == pytest.approx(12.0, rel=0.02)
    assert ride["minutes"] == 20.0
    assert ride["grade"] == "green"


def test_sync_is_idempotent(client):
    data = scenario()
    client.post("/api/sync", json=data, headers=AUTH)
    first = stats(client)
    again = client.post("/api/sync", json=data, headers=AUTH).json()
    assert again["points_new"] == 0
    assert stats(client) == first


def test_shift_end_sent_later(client):
    data = scenario()
    data["shifts"][0]["ended_at"] = None
    client.post("/api/sync", json=data, headers=AUTH)
    end = ms("2026-11-05T20:00:00")
    client.post("/api/sync", json={"shifts": [{"id": "shift-1", "started_at": end - 60 * MIN,
                                                "ended_at": end}]}, headers=AUTH)
    assert stats(client)["shifts"][0]["ended_at"] == "2026-11-05T20:00:00+01:00"


def test_resent_shift_without_end_keeps_end(client):
    data = scenario()
    client.post("/api/sync", json=data, headers=AUTH)
    data["shifts"][0]["ended_at"] = None
    client.post("/api/sync", json={"shifts": data["shifts"]}, headers=AUTH)
    assert stats(client)["shifts"][0]["ended_at"] is not None


def test_cancelled_ride_has_no_revenue(client):
    data = scenario()
    ride = data["rides"][0]
    ride.update(started_at=None, ended_at=ride["accepted_at"] + 4 * MIN, cancelled=True, payout=None)
    client.post("/api/sync", json=data, headers=AUTH)
    t = stats(client)["totals"]
    assert t["rides"] == 0 and t["cancelled"] == 1 and t["revenue"] == 0
    assert t["profit"] < 0                      # kilometres still cost money


def test_daily_series_and_range(client):
    for i, day in enumerate(["2026-11-03", "2026-11-04", "2026-11-05"]):
        client.post("/api/sync", json=scenario(day, f"s{i}", payout=20.0 + i * 10), headers=AUTH)
    d = stats(client, **{"from": "2026-11-03", "to": "2026-11-05"})
    assert [x["day"] for x in d["daily"]] == ["2026-11-03", "2026-11-04", "2026-11-05"]
    assert [x["revenue"] for x in d["daily"]] == [20.0, 30.0, 40.0]
    assert d["totals"]["revenue"] == 90.0
    only_one = stats(client, **{"from": "2026-11-04", "to": "2026-11-04"})
    assert only_one["totals"]["shifts"] == 1


def test_empty_range(client):
    t = stats(client)["totals"]
    assert t["shifts"] == 0 and t["km_total"] == 0 and t["profit_per_km"] == 0


def test_stats_default_range_works(client):
    r = client.get("/api/stats", headers=AUTH)
    assert r.status_code == 200 and r.json()["totals"]["shifts"] == 0


def test_stats_bad_range(client):
    r = client.get("/api/stats", params={"from": "2026-11-06", "to": "2026-11-05"}, headers=AUTH)
    assert r.status_code == 422
    r = client.get("/api/stats", params={"from": "2024-01-01", "to": "2026-11-05"}, headers=AUTH)
    assert r.status_code == 422


# ---------------------------------------------------------------- input validation

@pytest.mark.parametrize("patch", [
    {"points": [{"id": "p", "shift_id": "s", "ts": 1, "lat": 91.0, "lon": 19.0}]},
    {"points": [{"id": "p", "shift_id": "s", "ts": 1, "lat": 51.0, "lon": 181.0}]},
    {"points": [{"id": "p", "shift_id": "s", "ts": -5, "lat": 51.0, "lon": 19.0}]},
    {"rides": [{"id": "r", "shift_id": "s", "accepted_at": 100, "payout": -1}]},
    {"rides": [{"id": "r", "shift_id": "s", "accepted_at": 100, "started_at": 50}]},
    {"rides": [{"id": "r", "shift_id": "s", "accepted_at": 100, "started_at": 200, "ended_at": 150}]},
    {"shifts": [{"id": "s", "started_at": 100, "ended_at": 50}]},
    {"shifts": [{"id": "", "started_at": 100}]},
])
def test_sync_rejects_bad_data(client, patch):
    r = client.post("/api/sync", json=patch, headers=AUTH)
    assert r.status_code == 422
    assert stats(client, **{"from": "1970-01-01", "to": "1970-12-31"})["totals"]["shifts"] == 0


def test_sync_batch_limit(client):
    pts = line_points("s", 0, 1700, every_s=5)        # 20 401 points
    assert len(pts) > 20_000
    assert client.post("/api/sync", json={"points": pts}, headers=AUTH).status_code == 422


def test_bad_batch_saves_nothing(client):
    data = scenario()
    data["points"][-1]["lat"] = 200.0
    assert client.post("/api/sync", json=data, headers=AUTH).status_code == 422
    assert stats(client)["totals"]["shifts"] == 0


# ---------------------------------------------------------------- offer check + settings

def test_offer_check(client):
    r = client.post("/api/offer/check", headers=AUTH, json={
        "payout": 30, "pickup_km": 2, "trip_km": 10, "pickup_min": 5, "trip_min": 20})
    assert r.status_code == 200
    assert r.json() == {"payout": 30.0, "km": 14.0, "minutes": 30.0, "cost": 9.41, "profit": 20.59,
                        "per_km": 1.47, "per_hour": 41.18, "grade": "yellow"}


@pytest.mark.parametrize("body", [
    {"payout": -1, "pickup_km": 1, "trip_km": 1},
    {"payout": 10, "pickup_km": -1, "trip_km": 1},
    {"payout": 10, "pickup_km": 1},
    {"payout": "dużo", "pickup_km": 1, "trip_km": 1},
    {"payout": 10, "pickup_km": 1, "trip_km": 5000},
])
def test_offer_check_rejects_bad_input(client, body):
    assert client.post("/api/offer/check", json=body, headers=AUTH).status_code == 422


def test_settings_change_affects_offer(client):
    body = {"payout": 30, "pickup_km": 2, "trip_km": 10}
    before = client.post("/api/offer/check", json=body, headers=AUTH).json()
    r = client.put("/api/settings", json={"fuel_price": 8.0}, headers=AUTH)
    assert r.status_code == 200 and r.json()["fuel_price"] == 8.0
    after = client.post("/api/offer/check", json=body, headers=AUTH).json()
    assert after["cost"] > before["cost"]
    assert client.get("/api/settings", headers=AUTH).json()["fuel_price"] == 8.0


@pytest.mark.parametrize("values", [
    {"fuel_price": -1}, {"fuel_price": 31}, {"nieznane": 1},
    {"red_per_km": 2.0},                      # above the green threshold (1,00)
    {"green_per_h": 10.0},                    # below the red threshold (30)
])
def test_settings_validation(client, values):
    assert client.put("/api/settings", json=values, headers=AUTH).status_code == 422
    assert client.get("/api/settings", headers=AUTH).json() == DEFAULT_SETTINGS


def test_dashboard_page_served(client):
    r = client.get("/")
    assert r.status_code == 200 and "UberTrack" in r.text
