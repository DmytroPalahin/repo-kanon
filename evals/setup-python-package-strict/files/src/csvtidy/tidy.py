"""The tidying rules."""

from __future__ import annotations

import re

_SPACES = re.compile(r"\s+")


def tidy_header(name: str) -> str:
    """A header in snake_case: trimmed, lowercased, spaces and dashes as underscores."""
    return _SPACES.sub("_", name.strip().lower()).replace("-", "_")


def tidy_row(row: list[str], blank: str = "") -> list[str]:
    """A row with each cell trimmed, and blank cells replaced."""
    return [cell.strip() or blank for cell in row]
