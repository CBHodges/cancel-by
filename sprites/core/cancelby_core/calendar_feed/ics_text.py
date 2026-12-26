"""RFC 5545 text primitives: TEXT value escaping, 75-octet UTF-8 line folding and CRLF serialisation."""

FOLD_OCTETS = 75
CRLF = "\r\n"


def escape_text(value):
    """Escape a TEXT value (RFC 5545 3.3.11): backslash, semicolon, comma and newlines."""
    text = str(value if value is not None else "")
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = text.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,")
    return text.replace("\n", "\\n")


def fold(line):
    """Fold one content line at <= 75 octets without splitting a UTF-8 character (RFC 5545 3.1)."""
    parts, current, size = [], [], 0
    limit = FOLD_OCTETS
    for char in line:
        width = len(char.encode("utf-8"))
        if size + width > limit:
            parts.append("".join(current))
            current, size, limit = [], 0, FOLD_OCTETS - 1  # continuation lines start with one space
        current.append(char)
        size += width
    parts.append("".join(current))
    return (CRLF + " ").join(parts)


def serialize(lines):
    """Join content lines into a CRLF-terminated, folded iCalendar stream."""
    return "".join(fold(line) + CRLF for line in lines)
