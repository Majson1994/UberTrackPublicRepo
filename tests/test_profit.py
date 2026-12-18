"""Unit tests: is a ride worth it (W2 - poprawność wyliczeń)."""
import pytest

from app.db import DEFAULT_SETTINGS
from app.profit import cost_per_km, evaluate, evaluate_offer, grade, worse

S = dict(DEFAULT_SETTINGS)
# simple settings for boundary tests: 0,50 zł/km of cost, thresholds 1,00 / 0,60 zł/km and 45 / 30 zł/h
SB = {**S, "fuel_l_per_100km": 0.0, "fuel_price": 0.0, "wear_per_km": 0.5}


def test_cost_per_km_default():
    # 6 l/100 km x 6,20 zł + 0,30 zł zużycia
    assert cost_per_km(S) == pytest.approx(0.672)


def test_offer_example_from_docs():
    ev = evaluate_offer(30.0, pickup_km=2, trip_km=10, s=S, pickup_min=5, trip_min=20)
    assert ev.km == 14                       # pickup counted twice
    assert ev.cost == pytest.approx(9.408)
    assert ev.profit == pytest.approx(20.592)
    assert ev.per_km == pytest.approx(1.4709, abs=1e-4)      # green on its own
    assert ev.per_hour == pytest.approx(41.18, abs=0.01)     # yellow
    assert ev.grade == "yellow"                              # the worse of the two


@pytest.mark.parametrize("payout, expected", [
    (15.0, "green"),    # (15 - 5) / 10 km = 1,00 zł/km -> exactly the green threshold
    (14.99, "yellow"),  # just below green
    (11.0, "yellow"),   # 0,60 zł/km -> exactly the red threshold still yellow
    (10.99, "red"),     # just below red
    (0.0, "red"),
])
def test_per_km_boundaries(payout, expected):
    assert evaluate(payout, 10, None, SB).grade == expected


@pytest.mark.parametrize("minutes, expected", [
    (20, "green"),      # profit 15 zł in 20 min = 45 zł/h
    (21, "yellow"),     # 42,86 zł/h
    (30, "yellow"),     # 30 zł/h
    (31, "red"),        # 29,03 zł/h
])
def test_per_hour_boundaries(minutes, expected):
    ev = evaluate(20.0, 10, minutes, SB)       # 1,50 zł/km - green, so the hour rate decides
    assert ev.grade == expected


def test_without_time_only_km_counts():
    ev = evaluate_offer(30.0, 2, 10, S)
    assert ev.per_hour is None and ev.minutes is None
    assert ev.grade == "green"


def test_zero_km_ride():
    ev = evaluate(8.0, 0, 3, S)
    assert ev.cost == 0 and ev.profit == 8.0


@pytest.mark.parametrize("args", [(-1, 10, None), (10, -1, None), (10, 10, -5)])
def test_negative_input_rejected(args):
    with pytest.raises(ValueError):
        evaluate(*args, S)


def test_negative_offer_km_rejected():
    with pytest.raises(ValueError):
        evaluate_offer(10, -1, 5, S)


def test_grade_helpers():
    assert grade(1.0, 1.0, 0.6) == "green"
    assert worse("green", "red") == "red"
    assert worse("yellow", "green") == "yellow"


def test_as_dict_rounds_to_grosze():
    d = evaluate_offer(30.0, 2, 10, S, 5, 20).as_dict()
    assert d["cost"] == 9.41 and d["profit"] == 20.59 and d["grade"] == "yellow"
