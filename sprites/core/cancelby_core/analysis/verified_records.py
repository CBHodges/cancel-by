"""Verified records (contracts/verified.schema.json): one per supporting quote of an established deadline."""

from .. import contracts
from ..engine.outcome import RULE_VERSION

SUPPORTING = ("renewal_date", "renewal_anchor", "cadence", "notice", "counting_policy", "weekday_definition",
              "month_end_policy", "explicit_cutoff", "cutoff_inclusive", "governing_explicit", "expiration",
              "auto_renewal", "amendment")
RULE_ENUM = ("12.1", "12.2", "12.3", "12.4", "12.5", "12.6", "12.7", "12.8", "12.9", "12.10", "12.11", "12.12")


def build(item_id, artifact, claims, result, review):
    """Return contract-valid verified records, or [] when the deadline is not established by evidence."""
    if result.get("evidence") != "verified" or result.get("deadline") not in ("explicit", "calculated"):
        return []
    rule = next((r for r in result.get("rule_ids", []) if r in RULE_ENUM), None)
    if rule is None:
        return []
    records = []
    for claim in claims:
        if claim["status"] != "verified" or claim["field"] not in SUPPORTING or not claim.get("locator"):
            continue
        record = {"version": "1.0", "job": artifact["job"], "item": item_id,
                  "artifact_sha256": artifact["artifact_sha256"], "quote": claim["quote"],
                  "locator": claim["locator"], "meaning": "supports", "rule": rule,
                  "rule_version": RULE_VERSION, "deadline": result["date"], "review": review}
        records.append(contracts.validate("verified", record))
    return records
