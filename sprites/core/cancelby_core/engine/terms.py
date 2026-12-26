"""Verified term facts fed to the engine, each tied to the claim that supports it, plus engine options."""

from dataclasses import dataclass, field

TERM_FIELDS = (
    "renewal_date", "auto_renewal", "cadence", "renewal_anchor", "notice", "counting_policy",
    "weekday_definition", "month_end_policy", "explicit_cutoff", "governing_explicit", "cutoff_inclusive",
    "trial_end", "trial_conversion", "expiration", "notice_absent", "no_renewal_terms", "amendment",
    "no_supersession",
)


@dataclass(frozen=True)
class Fact:
    """One verified value and the claim reference (document#claim) that supports it."""

    value: object
    source: str


@dataclass
class Terms:
    """Verified facts grouped by term field; values are never invented or defaulted."""

    facts: dict = field(default_factory=dict)

    def add(self, name, value, source):
        """Record a verified fact; unknown term fields are rejected."""
        if name not in TERM_FIELDS:
            raise ValueError(f"unknown term field {name!r}")
        self.facts.setdefault(name, []).append(Fact(value, source))
        return self

    def all(self, name):
        """Every fact recorded for a field (duplicates from several documents preserved)."""
        return list(self.facts.get(name, []))

    def distinct(self, name):
        """Distinct values for a field in first-seen order."""
        seen = []
        for fact in self.facts.get(name, []):
            if fact.value not in seen:
                seen.append(fact.value)
        return seen

    def has(self, name):
        """True when at least one fact exists for the field."""
        return bool(self.facts.get(name))

    def one(self, name):
        """The single distinct value, or None when absent. Callers check conflicts first."""
        values = self.distinct(name)
        return values[0] if values else None

    def sources(self, name):
        """Claim references supporting a field."""
        return [fact.source for fact in self.facts.get(name, [])]


@dataclass(frozen=True)
class EngineOptions:
    """Explicit opt-ins and inputs that never come from defaults (Rules 6 and 10 are opt-in)."""

    opt_in_trial_fallback: bool = False
    opt_in_renewal_fallback: bool = False
    include_anchor: bool = False
    evidence_unreadable: bool = False
    business_calendar: tuple = ()
