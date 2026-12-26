"""Engine result model: independent evidence/deadline/decision axes and typed engine errors."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

ENGINE_VERSION = "cancelby-engine 1.0.0"
RULE_VERSION = "R3-12.1-12.12/1.0"

EVIDENCE_STATES = ("verified", "partial", "missing", "conflicting", "rejected", "unreadable", "unchecked")
DEADLINE_STATES = ("explicit", "calculated", "assumption", "not_applicable", "unresolved")
DATED_STATES = ("explicit", "calculated", "assumption")

# Evidence axis reported for each typed unresolved error (rule tests T_VII_*).
ERROR_EVIDENCE = {
    "unknown_counting": "verified",
    "unknown_month_end_policy": "verified",
    "ambiguous_local_time": "verified",
    "nonexistent_local_time": "verified",
    "arithmetic_overflow": "verified",
    "unknown_business_calendar": "partial",
    "unknown_weekday_definition": "partial",
    "unknown_cadence": "partial",
    "unknown_zone": "partial",
    "missing_date_component": "partial",
    "fallback_not_enabled": "partial",
    "conversion_not_established": "partial",
    "auto_renewal_unknown": "partial",
    "unreadable_evidence": "partial",
    "conflicting_terms": "conflicting",
    "missing_renewal_date": "missing",
    "missing_trial_end": "missing",
    "invalid_input": "unchecked",
}


class EngineError(ValueError):
    """Typed engine failure; `code` is a stable machine-readable error identifier."""

    def __init__(self, code, detail=""):
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code


@dataclass
class Outcome:
    """One engine decision. A date exists only for explicit, calculated or assumption deadlines."""

    evidence: str
    deadline: str
    date: date | None = None
    rule_ids: tuple = ()
    error: str | None = None
    fields: dict = field(default_factory=dict)
    explanation: str = ""
    label: str | None = None
    decision: str = "not_decided"

    def __post_init__(self):
        if self.evidence not in EVIDENCE_STATES:
            raise EngineError("invalid_input", f"evidence state {self.evidence}")
        if self.deadline not in DEADLINE_STATES:
            raise EngineError("invalid_input", f"deadline state {self.deadline}")
        if (self.date is not None) != (self.deadline in DATED_STATES):
            raise EngineError("invalid_input", "only dated deadline states may carry a date")

    def as_dict(self):
        """JSON-ready view with ISO dates."""
        return {"evidence": self.evidence, "deadline": self.deadline, "decision": self.decision,
                "date": self.date.isoformat() if self.date else None, "rule_ids": list(self.rule_ids),
                "error": self.error, "fields": dict(self.fields), "explanation": self.explanation,
                "label": self.label, "engine_version": ENGINE_VERSION, "rule_version": RULE_VERSION}


def unresolved(error, rule_ids=(), explanation="", evidence=None, **fields):
    """Unresolved outcome with no date; evidence defaults to the axis mapped for the error."""
    return Outcome(evidence=evidence or ERROR_EVIDENCE.get(error, "partial"), deadline="unresolved",
                   rule_ids=tuple(rule_ids), error=error, fields=fields, explanation=explanation)


def resolved(deadline, when, rule_ids, explanation, evidence="verified", label=None, **fields):
    """Dated outcome (explicit, calculated or assumption)."""
    return Outcome(evidence=evidence, deadline=deadline, date=when, rule_ids=tuple(rule_ids),
                   fields=fields, explanation=explanation, label=label)
