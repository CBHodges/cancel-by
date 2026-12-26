"""Agent Timeline: ordered, persisted step events with an explicit live/simulated/local mode label."""

import secrets

STEPS = ("box_watch", "quarantine_read", "checkpoint_wipe", "gemini_extraction", "quote_proof", "date_math",
         "alert", "box_audit_log")
TITLES = {
    "box_watch": "Box watch", "quarantine_read": "Quarantine read", "checkpoint_wipe": "Checkpoint wipe",
    "gemini_extraction": "Gemini extraction", "quote_proof": "Quote proof", "date_math": "Date math",
    "alert": "Gmail/Calendar alert", "box_audit_log": "Box audit log",
    "inbox_watch": "AgentMail inbox watch", "email_parse": "Email split (body + attachments)",
}
INBOX_STEPS = ("inbox_watch", "email_parse")  # email ingestion steps, outside the Walking Skeleton set
MODES = ("live", "simulated", "local", "deterministic", "skipped")


def new_run_id():
    """Opaque run identifier."""
    return "RUN-" + secrets.token_hex(6).upper()


class Timeline:
    """Records step events for one run; every event states whether the action was live or simulated."""

    def __init__(self, ops, run_id=None):
        self.ops = ops
        self.run_id = run_id or new_run_id()

    def step(self, step, status, mode, **detail):
        """Append an event; unknown steps or modes are programming errors."""
        if step not in STEPS and step not in INBOX_STEPS:
            raise ValueError(f"unknown timeline step {step}")
        if mode not in MODES:
            raise ValueError(f"unknown timeline mode {mode}")
        detail.setdefault("title", TITLES[step])
        return self.ops.add_event(self.run_id, step, status, mode, detail)

    def events(self, after=0):
        """Events recorded so far."""
        return self.ops.events(self.run_id, after)
