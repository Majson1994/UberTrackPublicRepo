"""Dashboard numbers: shifts, rides and GPS points -> kilometres, hours and money."""
from __future__ import annotations

import sqlite3
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from .profit import cost_per_km, evaluate
from .tracking import PHASES, split_km

TZ = ZoneInfo("Europe/Warsaw")
HOUR_MS = 3_600_000


def local_day(ms: int) -> str:
    return datetime.fromtimestamp(ms / 1000, TZ).date().isoformat()


def iso_local(ms: int | None) -> str | None:
    return None if ms is None else datetime.fromtimestamp(ms / 1000, TZ).isoformat(timespec="seconds")


def day_bounds(d_from: date, d_to: date) -> tuple[int, int]:
    start = datetime.combine(d_from, time.min, TZ)
    end = datetime.combine(d_to + timedelta(days=1), time.min, TZ)
    return int(start.timestamp() * 1000), int(end.timestamp() * 1000)


def _r(x: float | None, n: int = 2) -> float | None:
    return None if x is None else round(x, n)


def shift_summary(conn: sqlite3.Connection, shift: sqlite3.Row, s: dict, now_ms: int) -> dict:
    points = [dict(p) for p in conn.execute(
        "SELECT ts, lat, lon, acc, speed FROM points WHERE shift_id = ? ORDER BY ts", (shift["id"],))]
    rides = [dict(r) for r in conn.execute(
        "SELECT * FROM rides WHERE shift_id = ? ORDER BY accepted_at", (shift["id"],))]
    end = shift["ended_at"] or (points[-1]["ts"] if points else None) or now_ms
    km = split_km(points, rides, end)
    total_km = sum(km["total"].values())
    revenue = sum(r["payout"] or 0.0 for r in rides if not r["cancelled"])
    cost = total_km * cost_per_km(s)

    ride_rows = []
    for r in rides:
        rk = km["rides"][r["id"]]
        minutes = None
        if r["ended_at"] is not None:
            minutes = (r["ended_at"] - r["accepted_at"]) / 60_000
        row = {
            "id": r["id"],
            "accepted_at": iso_local(r["accepted_at"]),
            "cancelled": bool(r["cancelled"]),
            "km_dojazd": _r(rk["dojazd"]),
            "km_kurs": _r(rk["kurs"]),
            "minutes": _r(minutes, 1),
            "payout": r["payout"],
        }
        if r["payout"] is not None and not r["cancelled"]:
            row.update(evaluate(r["payout"], rk["dojazd"] + rk["kurs"], minutes, s).as_dict())
        ride_rows.append(row)

    return {
        "id": shift["id"],
        "day": local_day(shift["started_at"]),
        "started_at": iso_local(shift["started_at"]),
        "ended_at": iso_local(shift["ended_at"]),
        "hours": (end - shift["started_at"]) / HOUR_MS,
        "km": km["total"],
        "km_total": total_km,
        "rides": ride_rows,
        "revenue": revenue,
        "cost": cost,
    }


def dashboard(conn: sqlite3.Connection, d_from: date, d_to: date, s: dict, now_ms: int) -> dict:
    lo, hi = day_bounds(d_from, d_to)
    shifts = conn.execute(
        "SELECT * FROM shifts WHERE started_at >= ? AND started_at < ? ORDER BY started_at", (lo, hi)
    ).fetchall()
    summaries = [shift_summary(conn, sh, s, now_ms) for sh in shifts]

    km = dict.fromkeys(PHASES, 0.0)
    hours = revenue = cost = 0.0
    rides = cancelled = 0
    grades = {"green": 0, "yellow": 0, "red": 0}
    days: dict[str, dict] = {}
    for sm in summaries:
        for p in PHASES:
            km[p] += sm["km"][p]
        hours += sm["hours"]
        revenue += sm["revenue"]
        cost += sm["cost"]
        for r in sm["rides"]:
            if r["cancelled"]:
                cancelled += 1
                continue
            rides += 1
            if "grade" in r:
                grades[r["grade"]] += 1
        d = days.setdefault(sm["day"], {"day": sm["day"], "revenue": 0.0, "cost": 0.0,
                                        "km": 0.0, "hours": 0.0})
        d["revenue"] += sm["revenue"]
        d["cost"] += sm["cost"]
        d["km"] += sm["km_total"]
        d["hours"] += sm["hours"]

    km_total = sum(km.values())
    profit = revenue - cost
    daily = []
    for d in sorted(days.values(), key=lambda x: x["day"]):
        daily.append({
            "day": d["day"], "revenue": _r(d["revenue"]), "cost": _r(d["cost"]),
            "profit": _r(d["revenue"] - d["cost"]), "km": _r(d["km"]), "hours": _r(d["hours"]),
        })
    for sm in summaries:
        sm["hours"] = _r(sm["hours"])
        sm["km"] = {p: _r(v) for p, v in sm["km"].items()}
        sm["km_total"] = _r(sm["km_total"])
        sm["revenue"] = _r(sm["revenue"])
        sm["cost"] = _r(sm["cost"])

    return {
        "from": d_from.isoformat(),
        "to": d_to.isoformat(),
        "totals": {
            "shifts": len(summaries),
            "rides": rides,
            "cancelled": cancelled,
            "hours": _r(hours),
            "km": {p: _r(v) for p, v in km.items()},
            "km_total": _r(km_total),
            "empty_km_share": _r((km["wolne"] + km["dojazd"]) / km_total if km_total else 0.0, 3),
            "revenue": _r(revenue),
            "cost": _r(cost),
            "profit": _r(profit),
            "profit_per_hour": _r(profit / hours if hours else 0.0),
            "profit_per_km": _r(profit / km_total if km_total else 0.0),
            "grades": grades,
        },
        "daily": daily,
        "shifts": summaries,
    }
