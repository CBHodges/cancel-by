"""Offset conversion between Python code points and UTF-16 code units, with surrogate safety checks."""


class OffsetError(ValueError):
    """Offset outside the text or inside a UTF-16 surrogate pair."""


def _units(char):
    return 2 if ord(char) > 0xFFFF else 1


def has_lone_surrogate(text):
    """True when text contains an unpaired surrogate code point (not valid UTF-8/UTF-16 text)."""
    return any(0xD800 <= ord(c) <= 0xDFFF for c in text)


def utf16_length(text):
    """Length of text in UTF-16 code units."""
    return sum(_units(c) for c in text)


def cp_to_utf16(text, offset):
    """Convert a zero-based code-point offset (0..len) to a UTF-16 code-unit offset."""
    if isinstance(offset, bool) or not isinstance(offset, int) or not 0 <= offset <= len(text):
        raise OffsetError(f"code-point offset {offset!r} outside 0..{len(text)}")
    return utf16_length(text[:offset])


def utf16_to_cp(text, offset):
    """Convert a UTF-16 code-unit offset to a code-point offset; offsets inside a pair are rejected."""
    if isinstance(offset, bool) or not isinstance(offset, int) or offset < 0:
        raise OffsetError(f"UTF-16 offset {offset!r} is invalid")
    units = 0
    for index, char in enumerate(text):
        if units == offset:
            return index
        units += _units(char)
        if units > offset:
            raise OffsetError(f"UTF-16 offset {offset} splits a surrogate pair")
    if units == offset:
        return len(text)
    raise OffsetError(f"UTF-16 offset {offset} beyond text length {units}")


def span_to_utf16(text, start, end):
    """Half-open code-point span to a half-open UTF-16 span, validating order and bounds."""
    if end < start:
        raise OffsetError("span end precedes start")
    return cp_to_utf16(text, start), cp_to_utf16(text, end)
