"""Per-item results: unreadable and OCR-review gates, cross-document aggregation and display fields."""

from datetime import date

from ..engine.select import decide
from ..evidence.injection import indicators
from .terms_builder import build_terms, metadata


def _unreadable(doc):
    reason = doc["artifact"]["reason"] if doc["artifact"] else "not_read"
    return {"evidence": "unreadable", "deadline": "unresolved", "decision": "not_decided", "date": None,
            "rule_ids": [], "error": reason, "label": None,
            "explanation": f"The reader could not produce trustworthy text ({reason}); no deadline is calculated.",
            "fields": {}}


def _review_pending(doc):
    return {"evidence": "unchecked", "deadline": "unresolved", "decision": "not_decided", "date": None,
            "rule_ids": [], "error": "review_required", "label": "Confirm the scanned terms against the page image",
            "explanation": "OCR-extracted terms require human confirmation before any date is calculated.",
            "fields": {"review_required": True, "before_confirmation_date": None}}


def _days(result, as_of):
    fields = result["fields"]
    if result.get("date"):
        fields["days_remaining"] = (date.fromisoformat(result["date"]) - as_of).days
        if fields.get("display_date") and fields.get("utc_instant"):
            fields["display_days_remaining"] = (date.fromisoformat(fields["display_date"]) - as_of).days


def own_fields(claims):
    """Display echoes of a document's own verified terms (never fed back into the engine)."""
    own = {"auto_renewal": None, "cutoff_time": None, "time_zone": None, "renewal_date": None,
           "notice_value": None}
    for claim in claims:
        if claim.get("status") != "verified":
            continue
        field, value = claim["field"], claim["value"]
        if field in ("auto_renewal", "renewal_date") and own[field] is None:
            own[field] = value
        elif field == "notice" and own["notice_value"] is None:
            own.update(notice_value=value["value"], notice_unit=value["unit"])
        elif field == "cadence" and value:
            own.setdefault("billing_cycle", {"month": "monthly", "year": "annual"}[value["unit"]])
    return own


def _decorate(result, doc, meta, as_of):
    art = doc["artifact"] or {}
    diag = art.get("diagnostics") or {}
    result["fields"] = {**result.get("fields", {}), **{k: v for k, v in meta.items() if v is not None}}
    result["fields"].update(source_name=doc["ref"], method=art.get("method"),
                            ocr_invocations=diag.get("ocr_invocations", 0), review_confirmed=doc["review_ok"])
    flags = indicators(art.get("text") or "")
    if flags:
        result["fields"].update(injection_indicator=True, injection_flags=flags, hostile_claim_status="rejected",
                                cancellation_action_count=0, payment_action_count=0, decision_write_count=0,
                                outbound_request_count=0)
    for key, value in own_fields(doc["claims"]).items():
        result["fields"].setdefault(key, value)
    _days(result, as_of)
    return result


def _group_key(doc, meta):
    return meta.get("subscription_id") or f"doc:{doc['doc_id']}"


def _evaluate_group(members, as_of, options):
    """Merged outcome for documents that describe the same subscription."""
    merged = decide(build_terms([(d["ref"], d["claims"]) for d in members]), as_of, options).as_dict()
    results = {}
    for doc in members:
        own = decide(build_terms([(doc["ref"], doc["claims"])]), as_of, options)
        result = {**merged, "fields": dict(merged["fields"])}
        if len(members) > 1:
            others = [d["ref"] for d in members if d is not doc]
            result["fields"].update(candidate_deadline=own.date.isoformat() if own.date else None,
                                    conflict_with=others[0] if len(others) == 1 else others,
                                    own_rule_ids=list(own.rule_ids))
        results[doc["doc_id"]] = result
    return results


def evaluate_all(docs, as_of, options):
    """Results keyed by doc_id. docs: [{doc_id, ref, artifact, claims, review_ok, ocr}] in arrival order."""
    results, groups, metas = {}, {}, {}
    for doc in docs:
        metas[doc["doc_id"]] = metadata(doc["claims"])
        if not doc["artifact"] or doc["artifact"]["status"] != "ok":
            results[doc["doc_id"]] = _unreadable(doc)
        elif doc["ocr"] and not doc["review_ok"]:
            results[doc["doc_id"]] = _review_pending(doc)
        else:
            groups.setdefault(_group_key(doc, metas[doc["doc_id"]]), []).append(doc)
    for members in groups.values():
        results.update(_evaluate_group(members, as_of, options))
    by_id = {d["doc_id"]: d for d in docs}
    return {doc_id: _decorate(result, by_id[doc_id], metas[doc_id], as_of) for doc_id, result in results.items()}
