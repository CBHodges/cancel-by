"""Table-of-contents status: green/gray gate, accessible labels and 'Couldn't find it' states."""

DECISION_LABELS = {"not_decided": "Not decided", "keep": "Keep", "plan_to_cancel": "Plan to cancel"}
ESTABLISHED = ("explicit", "calculated", "not_applicable")
NOT_FOUND_ERRORS = ("missing_renewal_date", "missing_trial_end", "missing_notice", "missing_date_component")


def is_green(result, decision):
    """Green needs a recorded decision AND verified evidence AND an established deadline (never an
    assumption, unresolved conflict, user-only value or unconfirmed OCR term)."""
    return (decision in ("keep", "plan_to_cancel") and result.get("evidence") == "verified"
            and result.get("deadline") in ESTABLISHED and not result.get("fields", {}).get("review_required"))


def uncertainty_label(result):
    """Independent uncertainty text shown next to (never merged into) the decision label."""
    if result.get("evidence") == "unreadable":
        return "Couldn't read this document"
    if result.get("fields", {}).get("review_required"):
        return "Scanned terms need your confirmation against the page image"
    if result.get("error") in NOT_FOUND_ERRORS:
        return "Couldn't find it"
    if result.get("evidence") == "conflicting":
        return "Documents disagree — no deadline selected"
    if result.get("deadline") == "assumption":
        return result.get("label") or "Assumption"
    if result.get("deadline") == "not_applicable":
        return result.get("label") or "Not applicable"
    if result.get("deadline") == "unresolved":
        return "Couldn't find it"
    return "Verified"


def toc_entry(item, decision, version):
    """One Table-of-Contents row: color, labels and the three independent axes."""
    result = item["result"]
    green = is_green(result, decision)
    return {
        "item": item["id"], "company": item.get("company") or "Unknown company",
        "color": "green" if green else "gray", "decision": decision, "decision_version": version,
        "decision_label": DECISION_LABELS[decision], "uncertainty": uncertainty_label(result),
        "evidence": result.get("evidence"), "deadline": result.get("deadline"), "date": result.get("date"),
        "days_remaining": result.get("fields", {}).get("days_remaining"),
        "source_fixture": result.get("fields", {}).get("source_name"),
    }
