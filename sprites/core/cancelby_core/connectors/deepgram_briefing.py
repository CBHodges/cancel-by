"""Spoken daily briefing: plain sentences about upcoming cancel-by deadlines, plus a silent WAV fallback clip."""

import struct
from datetime import date

MAX_SPOKEN = 5
SAMPLE_RATE = 8000
FALLBACK_SECONDS = 0.25


def _spoken_date(value):
    try:
        day = date.fromisoformat(str(value))
    except ValueError:
        return str(value)
    return f"{day.strftime('%B')} {day.day}, {day.year}"


def _upcoming(items):
    rows = [r for r in items or [] if r.get("date") and isinstance(r.get("days_remaining"), int)
            and r["days_remaining"] >= 0 and r.get("decision") != "keep"]
    return sorted(rows, key=lambda r: (r["days_remaining"], str(r.get("company") or "")))


def _sentence(row):
    days = row["days_remaining"]
    when = "today" if days == 0 else ("tomorrow" if days == 1 else f"in {days} days")
    company = row.get("company") or "An unnamed subscription"
    return f"{company}: cancel by {_spoken_date(row['date'])}, {when}."


def build_briefing_text(items, as_of=None):
    """Concise natural-language briefing for Table of Contents rows (Keep decisions are left out)."""
    opening = "Good morning. This is your Cancel-By briefing"
    opening += f" for {_spoken_date(as_of)}." if as_of else "."
    upcoming = _upcoming(items)
    if not upcoming:
        return f"{opening} No upcoming cancellation deadlines need your attention."
    count = len(upcoming)
    parts = [opening, f"You have {count} upcoming cancellation deadline{'s' if count != 1 else ''}."]
    parts += [_sentence(row) for row in upcoming[:MAX_SPOKEN]]
    if count > MAX_SPOKEN:
        parts.append(f"{count - MAX_SPOKEN} more are listed on your dashboard.")
    parts.append("Every date is proven by an exact quote from your documents.")
    return " ".join(parts)


def silent_wav(seconds=FALLBACK_SECONDS, rate=SAMPLE_RATE):
    """Minimal valid 16-bit mono PCM WAV (44-byte header + silent samples) for the local fallback."""
    samples = b"\x00\x00" * int(rate * seconds)
    header = b"RIFF" + struct.pack("<I", 36 + len(samples)) + b"WAVE"
    header += b"fmt " + struct.pack("<IHHIIHH", 16, 1, 1, rate, rate * 2, 2, 16)
    header += b"data" + struct.pack("<I", len(samples))
    return header + samples
