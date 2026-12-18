"""UberTrack (wersja uproszczona) - REST API + dashboard."""
from __future__ import annotations

import hmac
import logging
import os
import secrets
import time
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, model_validator

from . import db
from .profit import evaluate_offer
from .stats import TZ, dashboard

log = logging.getLogger("ubertrack")
STATIC = Path(__file__).parent / "static"
MAX_POINTS = 20_000          # per sync request; the phone sends in batches


def api_token() -> str:
    token = os.environ.get("API_TOKEN", "")
    if len(token) < 16:
        token = secrets.token_urlsafe(24)
        os.environ["API_TOKEN"] = token
        log.warning("API_TOKEN not set (or shorter than 16 chars), generated one: %s", token)
    return token


@asynccontextmanager
async def lifespan(_app: FastAPI):
    api_token()
    db.init_db()
    yield


app = FastAPI(title="UberTrack", lifespan=lifespan)


def require_token(authorization: str = Header(default="")) -> None:
    expected = f"Bearer {api_token()}"
    if not hmac.compare_digest(authorization.encode(), expected.encode()):
        raise HTTPException(status_code=401, detail="zły lub brak tokenu")


def get_conn():
    with db.closing_conn() as conn:
        yield conn


# ---------------------------------------------------------------- models

Id = Field(min_length=1, max_length=64)


class ShiftIn(BaseModel):
    id: str = Id
    started_at: int = Field(ge=0)
    ended_at: int | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def _order(self):
        if self.ended_at is not None and self.ended_at < self.started_at:
            raise ValueError("koniec zmiany przed jej początkiem")
        return self


class RideIn(BaseModel):
    id: str = Id
    shift_id: str = Id
    accepted_at: int = Field(ge=0)
    started_at: int | None = Field(default=None, ge=0)
    ended_at: int | None = Field(default=None, ge=0)
    payout: float | None = Field(default=None, ge=0, le=10_000)
    cancelled: bool = False

    @model_validator(mode="after")
    def _order(self):
        times = [t for t in (self.accepted_at, self.started_at, self.ended_at) if t is not None]
        if times != sorted(times):
            raise ValueError("czasy kursu muszą iść po kolei: przyjęty <= start <= koniec")
        return self


class PointIn(BaseModel):
    id: str = Id
    shift_id: str = Id
    ts: int = Field(ge=0)
    lat: float = Field(ge=-90, le=90)
    lon: float = Field(ge=-180, le=180)
    acc: float | None = Field(default=None, ge=0)
    speed: float | None = Field(default=None, ge=0)


class SyncIn(BaseModel):
    shifts: list[ShiftIn] = []
    rides: list[RideIn] = []
    points: list[PointIn] = Field(default=[], max_length=MAX_POINTS)


class OfferIn(BaseModel):
    payout: float = Field(ge=0, le=10_000)
    pickup_km: float = Field(ge=0, le=500)
    trip_km: float = Field(ge=0, le=1000)
    pickup_min: float | None = Field(default=None, ge=0, le=600)
    trip_min: float | None = Field(default=None, ge=0, le=1200)


# ---------------------------------------------------------------- endpoints

@app.get("/api/health")
def health():
    return {"ok": True}


@app.post("/api/sync", dependencies=[Depends(require_token)])
def sync(body: SyncIn, conn=Depends(get_conn)):
    """Idempotent: the phone may send the same data again after a lost connection."""
    conn.executemany(
        "INSERT INTO shifts(id, started_at, ended_at) VALUES(?, ?, ?) "
        "ON CONFLICT(id) DO UPDATE SET ended_at = COALESCE(excluded.ended_at, shifts.ended_at)",
        [(s.id, s.started_at, s.ended_at) for s in body.shifts],
    )
    conn.executemany(
        "INSERT INTO rides(id, shift_id, accepted_at, started_at, ended_at, payout, cancelled) "
        "VALUES(?, ?, ?, ?, ?, ?, ?) ON CONFLICT(id) DO UPDATE SET "
        "started_at = excluded.started_at, ended_at = excluded.ended_at, "
        "payout = excluded.payout, cancelled = excluded.cancelled",
        [(r.id, r.shift_id, r.accepted_at, r.started_at, r.ended_at, r.payout, int(r.cancelled))
         for r in body.rides],
    )
    before = conn.total_changes
    conn.executemany(
        "INSERT OR IGNORE INTO points(id, shift_id, ts, lat, lon, acc, speed) VALUES(?, ?, ?, ?, ?, ?, ?)",
        [(p.id, p.shift_id, p.ts, p.lat, p.lon, p.acc, p.speed) for p in body.points],
    )
    return {
        "ok": True,
        "shifts": len(body.shifts),
        "rides": len(body.rides),
        "points_new": conn.total_changes - before,
    }


@app.post("/api/offer/check", dependencies=[Depends(require_token)])
def offer_check(body: OfferIn, conn=Depends(get_conn)):
    s = db.get_settings(conn)
    ev = evaluate_offer(body.payout, body.pickup_km, body.trip_km, s, body.pickup_min, body.trip_min)
    return ev.as_dict()


@app.get("/api/stats", dependencies=[Depends(require_token)])
def stats(
    date_from: date | None = Query(default=None, alias="from"),
    date_to: date | None = Query(default=None, alias="to"),
    conn=Depends(get_conn),
):
    today = datetime.now(TZ).date()
    d_to = date_to or today
    d_from = date_from or d_to - timedelta(days=6)
    if d_from > d_to:
        raise HTTPException(status_code=422, detail="data 'od' jest późniejsza niż 'do'")
    if (d_to - d_from).days > 366:
        raise HTTPException(status_code=422, detail="zakres najwyżej rok")
    return dashboard(conn, d_from, d_to, db.get_settings(conn), int(time.time() * 1000))


@app.get("/api/settings", dependencies=[Depends(require_token)])
def get_settings(conn=Depends(get_conn)):
    return db.get_settings(conn)


@app.put("/api/settings", dependencies=[Depends(require_token)])
def put_settings(values: dict[str, float], conn=Depends(get_conn)):
    errors = []
    for k, v in values.items():
        if k not in db.SETTING_LIMITS:
            errors.append(f"nieznane ustawienie: {k}")
            continue
        lo, hi = db.SETTING_LIMITS[k]
        if not lo <= v <= hi:
            errors.append(f"{k}: dozwolone {lo}-{hi}")
    merged = {**db.get_settings(conn), **values}
    if not errors and merged["red_per_km"] > merged["green_per_km"]:
        errors.append("próg czerwony zł/km wyższy niż zielony")
    if not errors and merged["red_per_h"] > merged["green_per_h"]:
        errors.append("próg czerwony zł/h wyższy niż zielony")
    if errors:
        raise HTTPException(status_code=422, detail=errors)
    db.save_settings(conn, values)
    return db.get_settings(conn)


@app.get("/", include_in_schema=False)
def index():
    return FileResponse(STATIC / "index.html")

