"""The weatherlog command."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone

from weatherlog import __version__
from weatherlog.store import Reading, add, connect, latest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="weatherlog")
    parser.add_argument("--db", default="weather.db")
    parser.add_argument("--version", action="version", version=__version__)
    sub = parser.add_subparsers(dest="command", required=True)
    log = sub.add_parser("log")
    log.add_argument("station")
    log.add_argument("celsius", type=float)
    show = sub.add_parser("show")
    show.add_argument("station")
    args = parser.parse_args(argv)
    db = connect(args.db)
    if args.command == "log":
        add(db, Reading(args.station, datetime.now(timezone.utc).isoformat(), args.celsius))
        return 0
    reading = latest(db, args.station)
    print(reading if reading else f"no reading for {args.station}")
    return 0
