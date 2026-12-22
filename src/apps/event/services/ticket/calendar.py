"""
Calendar utilities for event ticket emails.

Generates .ics calendar files and Google Calendar URLs for all-day events.
"""

import datetime
from urllib.parse import quote, urlencode

TIMEZONE = "America/Los_Angeles"


def generate_ics(
    *,
    event_uid,
    event_name,
    event_start_date,
    event_end_date,
    event_location,
    event_description="",
):
    """Generate an ICS calendar string for an inclusive all-day event range."""
    date_str = event_start_date.strftime("%Y%m%d")
    exclusive_end = (event_end_date + datetime.timedelta(days=1)).strftime("%Y%m%d")
    now = datetime.datetime.now(datetime.UTC).strftime("%Y%m%dT%H%M%SZ")

    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//Innovate to Grow//Ticket//EN",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        f"X-WR-TIMEZONE:{TIMEZONE}",
        "BEGIN:VEVENT",
        f"UID:{event_uid}@i2g.ucmerced.edu",
        f"DTSTAMP:{now}",
        f"DTSTART;VALUE=DATE:{date_str}",
        f"DTEND;VALUE=DATE:{exclusive_end}",
        f"SUMMARY:{_ics_escape(event_name)}",
        f"LOCATION:{_ics_escape(event_location)}",
    ]
    if event_description:
        lines.append(f"DESCRIPTION:{_ics_escape(event_description)}")
    lines += [
        "END:VEVENT",
        "END:VCALENDAR",
    ]
    return "\r\n".join(_fold(line) for line in lines)


def build_google_calendar_url(
    *,
    event_name,
    event_start_date,
    event_end_date,
    event_location,
    event_description="",
):
    """Build a Google Calendar URL for an inclusive all-day event range."""
    date_str = event_start_date.strftime("%Y%m%d")
    exclusive_end = (event_end_date + datetime.timedelta(days=1)).strftime("%Y%m%d")

    params = urlencode(
        {
            "action": "TEMPLATE",
            "text": event_name,
            "dates": f"{date_str}/{exclusive_end}",
            "location": event_location,
            "details": event_description or "",
            "ctz": TIMEZONE,
        },
        quote_via=quote,
    )
    return f"https://calendar.google.com/calendar/render?{params}"


def _ics_escape(text):
    """Escape special characters for ICS format; every line break (CRLF, CR or LF) becomes an escaped newline."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    return text.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,").replace("\n", "\\n")


def _fold(line, limit=75):
    """Fold a content line longer than ``limit`` octets (RFC 5545 3.1), never inside a UTF-8 character."""
    parts, current, size = [], "", 0
    for char in line:
        width = len(char.encode("utf-8"))
        if size + width > limit:
            parts.append(current)
            current, size = " ", 1  # A continuation line starts with one space, which counts toward its octets.
        current += char
        size += width
    parts.append(current)
    return "\r\n".join(parts)
