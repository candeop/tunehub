"""Normalization helpers for the advanced explore filters.

The repository receives values from JSON payloads and from the URL query
string, so the same logical filter can arrive as a list, a comma-separated
string or an empty value. These helpers keep that parsing out of the query
building code and make each rule independently testable.
"""

from datetime import date, datetime


def normalize_tags(value) -> list[str]:
    """Return a clean, de-duplicated list of tags from a string or iterable."""
    if value is None:
        return []

    if isinstance(value, str):
        candidates = value.split(",")
    else:
        try:
            candidates = list(value)
        except TypeError:
            candidates = [value]

    tags: list[str] = []
    for candidate in candidates:
        if candidate is None:
            continue
        tag = str(candidate).strip()
        if tag and tag not in tags:
            tags.append(tag)
    return tags


def parse_iso_date(value) -> date | None:
    """Parse ``YYYY-MM-DD`` (or a date/datetime) and return a date.

    Invalid and empty values return ``None`` so callers can ignore malformed
    URL parameters without breaking the rest of the search.
    """
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value

    try:
        return datetime.strptime(str(value).strip(), "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None


def parse_optional_int(value) -> int | None:
    """Parse a non-negative integer, ignoring invalid inputs."""
    if value is None or value == "" or isinstance(value, bool):
        return None

    try:
        parsed = int(str(value).strip())
    except (TypeError, ValueError):
        return None

    return parsed if parsed >= 0 else None
