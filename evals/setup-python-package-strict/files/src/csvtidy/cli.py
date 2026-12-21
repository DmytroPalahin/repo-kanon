"""Print a CSV file with tidy headers and cells."""

from __future__ import annotations

import argparse
import csv
import sys

from csvtidy import __version__
from csvtidy.tidy import tidy_header, tidy_row


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="csvtidy", description=__doc__)
    parser.add_argument("path", help="the CSV file to read")
    parser.add_argument("--blank", default="", help="the value for blank cells")
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    args = parser.parse_args(argv)
    with open(args.path, newline="", encoding="utf-8") as source:
        reader = csv.reader(source)
        writer = csv.writer(sys.stdout)
        header = next(reader, None)
        if header is None:
            return 0
        writer.writerow([tidy_header(name) for name in header])
        for row in reader:
            writer.writerow(tidy_row(row, blank=args.blank))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
