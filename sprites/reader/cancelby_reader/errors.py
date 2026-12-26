"""Typed reader failure carrying one frozen failure-contract reason code."""

FAILURE_REASONS = ("blank", "unsupported", "corrupt", "low_confidence", "timeout", "resource_limit",
                   "active_content", "reset_failed")


class ReaderFailure(Exception):
    """Raised by any extractor to stop a job with an explicit failure-contract reason."""

    def __init__(self, reason, detail="", flags=(), ocr_invocations=0):
        if reason not in FAILURE_REASONS:
            raise ValueError(f"unknown failure reason {reason!r}")
        super().__init__(f"{reason}: {detail}" if detail else reason)
        self.reason = reason
        self.flags = list(flags)
        self.ocr_invocations = ocr_invocations
