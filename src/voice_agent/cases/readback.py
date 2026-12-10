"""Time-bound confirmation for callback writes (pure functions, no state).

The Solar sandbox's confirmation is a bare boolean: any "yes" after any question allows any write.
For callbacks the resumable sandbox keeps the agent text the caller actually confirmed and checks the
write against it: the readback must name the slot's date and exactly its time. A "yes" that also
changes something ("Yes, actually make it 4") is not a confirmation of the readback.
"""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta

from voice_agent.inference.crm import is_confirmation
from voice_agent.utils.common import BUSINESS_TZ, parse_time

CORRECTION = re.compile(r"\b(actually|instead|make it|change|but|rather|no wait)\b", re.I)
TIME = re.compile(
    r"\b(?:(?P<h12>\d{1,2})(?:[:.](?P<m12>[0-5]\d))?\s*(?P<ap>[ap])\.?\s*m\b\.?"
    r"|(?P<h24>[01]?\d|2[0-3]):(?P<m24>[0-5]\d)\b"
    r"|(?P<noon>noon|midday)"
    r"|(?P<hoc>\d{1,2})\s*o'?\s*clock)", re.I)
BARE_AT = re.compile(r"\b(at|around|by)\s+\d{1,2}\b", re.I)
WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
MONTHS = {m: i + 1 for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct",
                                          "nov", "dec"])}
_MONTH = r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sept?(?:ember)?|" \
         r"oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\b"
DATE = re.compile(
    r"\b(?P<wd>" + "|".join(WEEKDAYS) + r")\b"
    r"|\b(?P<rel>today|tomorrow)\b"
    r"|\b(?P<d1>\d{1,2})(?:st|nd|rd|th)?\s+(?:of\s+)?(?P<m1>" + _MONTH + ")"
    r"|\b(?P<m2>" + _MONTH + r")\s+(?P<d2>\d{1,2})(?:st|nd|rd|th)?\b", re.I)


def _local(value) -> datetime:
    return value.astimezone(BUSINESS_TZ) if isinstance(value, datetime) else parse_time(str(value))


def _time_of(m) -> tuple | None:
    if m["h12"]:
        h, mi = int(m["h12"]), int(m["m12"] or 0)
        if not 1 <= h <= 12:
            return None
        return (h % 12 + (12 if m["ap"].lower() == "p" else 0), mi)
    if m["h24"]:
        return (int(m["h24"]), int(m["m24"]))
    if m["noon"]:
        return (12, 0)
    h = int(m["hoc"])
    if 1 <= h <= 5:
        return (h + 12, 0)
    return (h, 0) if 6 <= h <= 12 else None


def _date_of(m, today: date) -> date | None:
    if m["wd"]:
        return today + timedelta(days=(WEEKDAYS.index(m["wd"].lower()) - today.weekday()) % 7)
    if m["rel"]:
        return today + timedelta(days=0 if m["rel"].lower() == "today" else 1)
    day, month = (m["d1"], m["m1"]) if m["d1"] else (m["d2"], m["m2"])
    try:
        found = date(today.year, MONTHS[month.lower()[:3]], int(day))
    except ValueError:
        return None
    return found if found >= today else found.replace(year=today.year + 1)


def extract_slots(text: str, now) -> dict:
    """Times as (hour, minute) and dates, in order of mention, resolved against the session clock.
    Weekday names mean the next such day (today included); ``o'clock`` 1-5 is pm."""
    text = text or ""
    today = _local(now).date()
    times = [t for m in TIME.finditer(text) if (t := _time_of(m))]
    dates = [d for m in DATE.finditer(text) if (d := _date_of(m, today))]
    return {"times": times, "dates": dates}


def mentions_time(text: str) -> bool:
    return any(_time_of(m) for m in TIME.finditer(text or "")) or bool(BARE_AT.search(text or ""))


def is_plain_confirmation(agent_text: str, caller_text: str) -> bool:
    """A yes to a question that does not also change something."""
    return is_confirmation(agent_text, caller_text) and not CORRECTION.search(caller_text or "")


def is_slot_confirmation(agent_text: str, caller_text: str) -> bool:
    """A plain yes that names no time of its own: only then is ``agent_text`` the confirmed readback."""
    return is_plain_confirmation(agent_text, caller_text) and not mentions_time(caller_text)


def _slot(at) -> tuple:
    dt = _local(at)
    return (dt.hour, dt.minute), dt.date()


def check_schedule_readback(confirmed_text: str, at, now) -> str | None:
    """The confirmed readback must name exactly the slot's time and only the slot's date."""
    found = extract_slots(confirmed_text, now)
    want_time, want_date = _slot(at)
    if not found["times"]:
        return "readback_missing_time"
    if set(found["times"]) != {want_time}:
        return "confirmed_time_mismatch"
    if not found["dates"]:
        return "readback_missing_date"
    if set(found["dates"]) != {want_date}:
        return "confirmed_date_mismatch"
    return None


def check_reschedule_readback(confirmed_text: str, old_at, new_at, now) -> str | None:
    """Times and dates mentioned are within {old, new} and the last mentioned is the new one."""
    found = extract_slots(confirmed_text, now)
    (old_t, old_d), (new_t, new_d) = _slot(old_at), _slot(new_at)
    if not found["times"]:
        return "readback_missing_time"
    if not set(found["times"]) <= {old_t, new_t} or found["times"][-1] != new_t:
        return "confirmed_time_mismatch"
    if not found["dates"]:
        return "readback_missing_date"
    if not set(found["dates"]) <= {old_d, new_d} or found["dates"][-1] != new_d:
        return "confirmed_date_mismatch"
    return None


def check_cancel_readback(confirmed_text: str, at, now) -> str | None:
    """A cancellation readback must name the time being cancelled (and no other); a date is optional."""
    found = extract_slots(confirmed_text, now)
    want_time, want_date = _slot(at)
    if not found["times"]:
        return "readback_missing_time"
    if set(found["times"]) != {want_time}:
        return "confirmed_time_mismatch"
    if found["dates"] and set(found["dates"]) != {want_date}:
        return "confirmed_date_mismatch"
    return None
