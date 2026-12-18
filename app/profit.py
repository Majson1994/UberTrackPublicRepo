"""Is a ride worth it?

Offer check (before accepting):
    km      = 2 x dojazd + kurs        - the pickup leg is counted twice: there and back,
                                         because after a far pickup you usually return empty
    koszt   = km x (paliwo/km + zużycie/km)
    zysk    = wypłata - koszt
    zł/km   = zysk / km
    zł/h    = zysk / (2 x czas dojazdu + czas kursu)

Each of zł/km and zł/h gets a grade: green from the "green" threshold, red below the "red"
threshold, yellow in between. The offer gets the worse of the two grades.

Finished rides are counted the same way, but with the kilometres and minutes really
driven (from GPS), without the doubled pickup.
"""
from __future__ import annotations

from dataclasses import asdict, dataclass

GRADES = ("red", "yellow", "green")   # worst first


def cost_per_km(s: dict) -> float:
    return s["fuel_l_per_100km"] / 100.0 * s["fuel_price"] + s["wear_per_km"]


def grade(value: float, green_from: float, red_below: float) -> str:
    if value >= green_from:
        return "green"
    if value < red_below:
        return "red"
    return "yellow"


def worse(a: str, b: str) -> str:
    return a if GRADES.index(a) <= GRADES.index(b) else b


@dataclass
class Evaluation:
    payout: float
    km: float
    minutes: float | None
    cost: float
    profit: float
    per_km: float
    per_hour: float | None
    grade: str

    def as_dict(self) -> dict:
        out = asdict(self)
        for k, v in out.items():
            if isinstance(v, float):
                out[k] = round(v, 2)
        return out


def evaluate(payout: float, km: float, minutes: float | None, s: dict) -> Evaluation:
    if payout < 0 or km < 0 or (minutes is not None and minutes < 0):
        raise ValueError("kwota, kilometry i czas nie mogą być ujemne")
    cost = km * cost_per_km(s)
    profit = payout - cost
    # a zero-km ride (e.g. cancelled at the door) has no meaningful zł/km - treat it as all profit
    per_km = profit / km if km > 0 else profit
    g = grade(per_km, s["green_per_km"], s["red_per_km"])
    per_hour = None
    if minutes is not None and minutes > 0:
        per_hour = profit / (minutes / 60.0)
        g = worse(g, grade(per_hour, s["green_per_h"], s["red_per_h"]))
    return Evaluation(payout, km, minutes, cost, profit, per_km, per_hour, g)


def evaluate_offer(
    payout: float,
    pickup_km: float,
    trip_km: float,
    s: dict,
    pickup_min: float | None = None,
    trip_min: float | None = None,
) -> Evaluation:
    if pickup_km < 0 or trip_km < 0:
        raise ValueError("kilometry nie mogą być ujemne")
    km = 2 * pickup_km + trip_km
    minutes = None
    if pickup_min is not None and trip_min is not None:
        minutes = 2 * pickup_min + trip_min
    return evaluate(payout, km, minutes, s)
