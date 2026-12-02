"""Number, hour, date and word formatting for the report.

Figures in the report are rounded for reading; the JSON keeps the exact numbers.
"""

import math
from datetime import datetime, timezone

NBSP = chr(0xA0)  # kept out of the source: a literal one is invisible in review

MONTHS = (
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
)


def number(value):
    """A whole number with thousands separators."""
    return format(int(value), ",")


def count_text(value, estimated=False, unknown=False):
    """A count that may be an estimate ("≈") or a lower bound ("+")."""
    text = number(value)
    if estimated:
        text = "≈" + NBSP + text
    if unknown:
        text += "+"
    return text


def count_noun(value, singular, plural=None):
    return "%s %s" % (number(value), singular if value == 1 else plural or singular + "s")


def is_are(value):
    return "is" if value == 1 else "are"


def whole_hours(value):
    """Round half up: 0.5 h is shown as 1 h, not as 0 h."""
    return int(math.floor(value + 0.5))


def hours(value):
    """Hours rounded to a whole number; a small positive amount reads "<1"."""
    if value is None:
        return "—"
    whole = whole_hours(value)
    if whole == 0 and value > 0:
        return "<1"
    return number(whole)


def hours_range(low, high):
    low_text, high_text = hours(low), hours(high)
    if low_text == high_text:
        return "%s h" % low_text
    return "%s–%s h" % (low_text, high_text)


def percent(part, whole):
    if not whole:
        return "0%"
    share = 100.0 * part / whole
    if 0 < share < 1:
        return "<1%"
    return "%d%%" % whole_hours(share)


def size_text(value):
    if value is None:
        return "—"
    amount = float(value)
    for unit in ("B", "KB", "MB", "GB"):
        if amount < 1024:
            return "%d B" % value if unit == "B" else "%.1f %s" % (amount, unit)
        amount /= 1024
    return "%.1f TB" % amount


def readable_time(text):
    """ "2 December 2026, 14:05 UTC" from an ISO 8601 string, or the text as it came."""
    try:
        value = datetime.fromisoformat(str(text).strip().replace("Z", "+00:00"))
    except ValueError:
        return str(text)
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    value = value.astimezone(timezone.utc)
    return "%d %s %d, %02d:%02d UTC" % (
        value.day,
        MONTHS[value.month - 1],
        value.year,
        value.hour,
        value.minute,
    )
