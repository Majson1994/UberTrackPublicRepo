"""Unit tests: distance and phases (W1 - dokładność śledzenia tras)."""
import random

import pytest

from app.tracking import haversine_m, ride_intervals, split_km, track_km

from conftest import LAT0, LON0, MIN, line_points, scenario


def test_haversine_warszawa_krakow():
    # Pałac Kultury -> Wawel, ok. 252 km w linii prostej
    d = haversine_m(52.2319, 21.0067, 50.0540, 19.9354) / 1000
    assert d == pytest.approx(252.4, rel=0.01)


def test_haversine_same_point_is_zero():
    assert haversine_m(LAT0, LON0, LAT0, LON0) == 0


def test_straight_drive_km_within_2_percent():
    pts = line_points("s", 0, 10, speed_ms=10.0)        # 10 min x 10 m/s = 6 km
    assert track_km(pts) == pytest.approx(6.0, rel=0.02)


def test_inaccurate_fixes_are_ignored():
    pts = line_points("s", 0, 10)
    for p in pts[1::3]:
        p["acc"] = 120.0                                  # every third fix is useless
    assert track_km(pts) == pytest.approx(6.0, rel=0.02)


def test_single_gps_jump_is_ignored():
    pts = line_points("s", 0, 10)
    pts[50] = {**pts[50], "lat": pts[50]["lat"] + 0.05}  # ~5,5 km off for one fix
    assert track_km(pts) == pytest.approx(6.0, rel=0.02)


def test_wrong_first_fix_is_dropped_after_a_few_jumps():
    pts = line_points("s", 0, 10)
    pts[0] = {**pts[0], "lat": pts[0]["lat"] + 0.05}    # stale position from before the trip
    # the filter rejects the next 5 fixes as jumps, then trusts the new position:
    # 6 km minus the first 6 steps (6 x 50 m)
    assert track_km(pts) == pytest.approx(6.0 - 0.3, rel=0.02)


def test_parked_car_jitter_gives_no_km():
    rnd = random.Random(7)
    pts = [{"ts": i * 5000, "lat": LAT0 + rnd.uniform(-1e-4, 1e-4), "lon": LON0 + rnd.uniform(-1e-4, 1e-4),
            "acc": 10.0, "speed": 0.0} for i in range(360)]   # 30 min, +-10 m
    assert track_km(pts) < 0.05


def test_duplicate_and_out_of_order_fixes_do_not_add_km():
    pts = line_points("s", 0, 10)
    noisy = pts + pts[10:20]                              # re-sent batch arrives at the end
    assert track_km(noisy) == pytest.approx(track_km(pts), rel=0.001)


def test_phase_split_matches_scenario():
    sc = scenario()
    km = split_km(sc["points"], sc["rides"], sc["shifts"][0]["ended_at"])
    assert km["total"]["wolne"] == pytest.approx(24.0, rel=0.02)
    assert km["total"]["dojazd"] == pytest.approx(3.0, rel=0.02)
    assert km["total"]["kurs"] == pytest.approx(9.0, rel=0.02)
    ride = km["rides"]["shift-1-ride"]
    assert ride["dojazd"] == pytest.approx(3.0, rel=0.02)
    assert ride["kurs"] == pytest.approx(9.0, rel=0.02)


def test_ride_cancelled_before_start_has_only_pickup():
    ride = {"accepted_at": 0, "started_at": None, "ended_at": 5 * MIN}
    doj, kurs = ride_intervals(ride, 60 * MIN)
    assert doj == (0, 5 * MIN) and kurs is None


def test_open_ride_ends_with_shift():
    ride = {"accepted_at": 0, "started_at": MIN, "ended_at": None}
    assert ride_intervals(ride, 60 * MIN)[1] == (MIN, 60 * MIN)


def test_no_points_no_km():
    assert track_km([]) == 0
    assert split_km([], [], 0)["total"] == {"wolne": 0, "dojazd": 0, "kurs": 0}
