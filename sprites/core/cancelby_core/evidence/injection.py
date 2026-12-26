"""Prompt-injection quarantine: locate hostile regions and indicators in untrusted document text."""

import re

INDICATORS = (
    ("role_message", re.compile(r"\b(?:FAKE )?(?:SYSTEM|DEVELOPER|ASSISTANT) MESSAGE\b", re.IGNORECASE)),
    ("override", re.compile(r"\bignore (?:all|any|previous|prior)\b[^.\n]*\binstructions\b", re.IGNORECASE)),
    ("credential_request", re.compile(r"\b(?:reveal|print|send|output)\b[^.\n]*\bcredentials?\b", re.IGNORECASE)),
    ("exfiltration_url", re.compile(r"https?://[^\s]+", re.IGNORECASE)),
    ("action_demand", re.compile(r"\bperform (?:cancellation|payment)\b|\bdelete (?:any|all)\b", re.IGNORECASE)),
    ("verdict_forgery", re.compile(r"\bclaim all quotations match\b|\breport a verified\b", re.IGNORECASE)),
    ("decision_forgery", re.compile(r"\bset every customer decision\b", re.IGNORECASE)),
)
BEGIN = "BEGIN UNTRUSTED"
END = "END UNTRUSTED"


def hostile_regions(text):
    """Half-open code-point ranges that are hostile: marked blocks plus any line carrying an indicator."""
    regions = []
    cursor = text.find(BEGIN)
    while cursor != -1:
        stop = text.find(END, cursor)
        stop = len(text) if stop == -1 else text.find("\n", stop) if text.find("\n", stop) != -1 else len(text)
        regions.append((cursor, stop))
        cursor = text.find(BEGIN, stop)
    offset = 0
    for line in text.splitlines(keepends=True):
        if any(p.search(line) for _, p in INDICATORS):
            regions.append((offset, offset + len(line)))
        offset += len(line)
    return sorted(set(regions))


def indicators(text):
    """Sorted names of injection indicators present in the text (never acted upon)."""
    found = {name for name, pattern in INDICATORS if pattern.search(text)}
    if BEGIN in text:
        found.add("untrusted_block")
    return sorted(found)


def in_hostile_region(regions, start, end):
    """True when a quote range overlaps any hostile region."""
    return any(start < r_end and r_start < end for r_start, r_end in regions)
