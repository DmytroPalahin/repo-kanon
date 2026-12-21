"""The SQLite store of readings."""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass


@dataclass(frozen=True)
class Reading:
    station: str
    at: str
    celsius: float


def connect(path: str) -> sqlite3.Connection:
    db = sqlite3.connect(path)
    db.execute("CREATE TABLE IF NOT EXISTS readings (station TEXT, at TEXT, celsius REAL)")
    return db


def add(db: sqlite3.Connection, reading: Reading) -> None:
    db.execute(
        "INSERT INTO readings VALUES (?, ?, ?)", (reading.station, reading.at, reading.celsius)
    )
    db.commit()


def latest(db: sqlite3.Connection, station: str) -> Reading | None:
    row = db.execute(
        "SELECT station, at, celsius FROM readings WHERE station = ? ORDER BY at DESC LIMIT 1",
        (station,),
    ).fetchone()
    return Reading(*row) if row else None
