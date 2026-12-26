"""Process-wide network guard: an audit hook that refuses every socket or urllib operation."""

import sys

BLOCKED_PREFIXES = ("socket.", "urllib.", "http.", "ftplib.", "smtplib.", "imaplib.", "poplib.", "nntplib.",
                    "telnetlib.", "webbrowser.")
_installed: list[bool] = []


def audit_hook(event, args):
    """Raise PermissionError for any network audit event; ignore everything else."""
    if event.startswith(BLOCKED_PREFIXES):
        raise PermissionError(f"network access is blocked in cancelby-reader ({event})")


def install():
    """Install the hook once (audit hooks cannot be removed, so only the reader CLI calls this)."""
    if not _installed:
        sys.addaudithook(audit_hook)
        _installed.append(True)
