"""SQLite storage. One file is enough for a single driver."""
from __future__ import annotations

import json
import os
import sqlite3
from contextlib import contextmanager

SCHEMA = """
CREATE TABLE IF NOT EXISTS shifts (
    id          TEXT PRIMARY KEY,
    started_at  INTEGER NOT NULL,          -- epoch ms
    ended_at    INTEGER
);
CREATE INDEX IF NOT EXISTS shifts_started ON shifts(started_at);

CREATE TABLE IF NOT EXISTS rides (
    id           TEXT PRIMARY KEY,
    shift_id     TEXT    NOT NULL,
    accepted_at  INTEGER NOT NULL,         -- "Przyjęty": driving to the passenger starts
    started_at   INTEGER,                  -- "Start kursu": passenger in the car
    ended_at     INTEGER,                  -- "Koniec" (or cancel time)
    payout       REAL,                     -- amount for the driver, zł
    cancelled    INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS rides_shift ON rides(shift_id);

CREATE TABLE IF NOT EXISTS points (
    id        TEXT PRIMARY KEY,            -- UUID from the phone, so a re-send is ignored
    shift_id  TEXT    NOT NULL,
    ts        INTEGER NOT NULL,
    lat       REAL    NOT NULL,
    lon       REAL    NOT NULL,
    acc       REAL,                        -- accuracy in metres
    speed     REAL                         -- m/s
);
CREATE INDEX IF NOT EXISTS points_shift_ts ON points(shift_id, ts);

CREATE TABLE IF NOT EXISTS settings (
    key    TEXT PRIMARY KEY,
    value  TEXT NOT NULL
);
"""

DEFAULT_SETTINGS: dict[str, float] = {
    "fuel_l_per_100km": 6.0,      # spalanie
    "fuel_price": 6.2,            # zł/l
    "wear_per_km": 0.30,          # zużycie auta zł/km (opony, serwis, utrata wartości)
    "green_per_km": 1.0,          # ocena kursu: od tej wartości zł/km zielony
    "red_per_km": 0.6,            # poniżej czerwony, pomiędzy żółty
    "green_per_h": 45.0,          # to samo dla zł/h
    "red_per_h": 30.0,
}

SETTING_LIMITS: dict[str, tuple[float, float]] = {
    "fuel_l_per_100km": (0, 30),
    "fuel_price": (0, 30),
    "wear_per_km": (0, 10),
    "green_per_km": (0, 20),
    "red_per_km": (0, 20),
    "green_per_h": (0, 500),
    "red_per_h": (0, 500),
}


def db_path() -> str:
    return os.environ.get("DB_PATH", "data/ubertrack.db")


def connect() -> sqlite3.Connection:
    conn = sqlite3.connect(db_path(), check_same_thread=False, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    return conn


def init_db() -> None:
    folder = os.path.dirname(db_path())
    if folder:
        os.makedirs(folder, exist_ok=True)
    with closing_conn() as conn:
        conn.executescript(SCHEMA)


@contextmanager
def closing_conn():
    conn = connect()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def get_settings(conn: sqlite3.Connection) -> dict[str, float]:
    out = dict(DEFAULT_SETTINGS)
    for row in conn.execute("SELECT key, value FROM settings"):
        if row["key"] in out:
            try:
                out[row["key"]] = float(json.loads(row["value"]))
            except (ValueError, TypeError):
                pass
    return out


def save_settings(conn: sqlite3.Connection, values: dict[str, float]) -> None:
    conn.executemany(
        "INSERT INTO settings(key, value) VALUES(?, ?) "
        "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
        [(k, json.dumps(v)) for k, v in values.items()],
    )
