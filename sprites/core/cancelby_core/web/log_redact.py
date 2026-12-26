"""Log redaction: strip the calendar feed token from request paths in uvicorn access and error logs."""

import logging
import re

FEED_PATH = re.compile(r"(/calendar/)[^/\s?#\"']+(\.ics)")
LOGGERS = ("uvicorn.access", "uvicorn.error", "uvicorn", "httpx", "fastapi")


def redact(text):
    """Replace any /calendar/<token>.ics path segment with a placeholder."""
    return FEED_PATH.sub(r"\1[redacted]\2", text)


def _clean(value):
    return redact(value) if isinstance(value, str) else value


class FeedTokenRedactor(logging.Filter):
    """Rewrites a record's message and arguments before any handler formats it."""

    def filter(self, record):
        """Redact in place; never drops the record."""
        record.msg = _clean(record.msg)
        if isinstance(record.args, tuple):
            record.args = tuple(_clean(arg) for arg in record.args)
        elif isinstance(record.args, dict):
            record.args = {key: _clean(arg) for key, arg in record.args.items()}
        return True


def install():
    """Attach the redactor to the server loggers once (idempotent; survives uvicorn's log config)."""
    for name in LOGGERS:
        logger = logging.getLogger(name)
        if not any(isinstance(existing, FeedTokenRedactor) for existing in logger.filters):
            logger.addFilter(FeedTokenRedactor())
