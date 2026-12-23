"""Date parsing and display without application-specific configuration."""

import datetime as dt

_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")


def today(timezone: dt.tzinfo):
    return dt.datetime.now(timezone).date()


def format_date(day: dt.date, *, reference: dt.date):
    """Format a date with a relative label when near the reference day."""
    text = day.strftime("%A, %b %d, %Y")
    label = {0: "Today", 1: "Tomorrow", -1: "Yesterday"}.get((day - reference).days)
    return f"{text} · {label}" if label else text


def parse_date(raw) -> dt.date | None:
    """Parse year-month-day dates, including Persian and Arabic digits.

    Accept hyphens, slashes or dots as separators.
    """
    parts = raw.strip().translate(_DIGITS).replace("/", "-").replace(".", "-").split("-")
    if len(parts) != 3 or not all(p.isdigit() for p in parts) or len(parts[0]) != 4:
        return None

    try:
        return dt.date(int(parts[0]), int(parts[1]), int(parts[2]))
    except ValueError:
        return None
