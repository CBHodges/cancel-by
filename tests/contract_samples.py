"""Positive and malformed T_CONTRACT sample messages for the five frozen wire contracts."""

import copy
import hashlib

ORIGINAL = hashlib.sha256(b"F05 original bytes").hexdigest()
ARTIFACT = hashlib.sha256(b"F05 extracted text").hexdigest()
RECORD = hashlib.sha256(b"F05 verified record").hexdigest()
QUOTE = "Cancellation notice must be received 30 calendar days before the renewal date."
TEN_MIB = 10 * 1024 * 1024


def valid_samples():
    """{contract: [valid messages]} covering every boundary."""
    span = {"page": 1, "start": 0, "end": 54}
    return {
        "input": [
            {"version": "1.0", "job": "JOB-F05-0001", "original_sha256": ORIGINAL, "media": "text/plain", "byte_length": 513},
            {"version": "1.0", "job": "JOB_F14", "original_sha256": ORIGINAL, "media": "application/pdf", "byte_length": TEN_MIB},
            {"version": "1.0", "job": "J1", "original_sha256": ORIGINAL, "media": "message/rfc822", "byte_length": 1},
        ],
        "reader": [
            {"version": "1.0", "job": "JOB-F05-0001", "original_sha256": ORIGINAL, "artifact_sha256": ARTIFACT,
             "method": "native", "engine": "plaintext 1.0", "text": QUOTE, "spans": [span]},
            {"version": "1.0", "job": "JOB-F14", "original_sha256": ORIGINAL, "artifact_sha256": ARTIFACT,
             "method": "ocr", "engine": "tesseract 5", "text": "x", "spans": [dict(span, box=[0, 0, 10.5, 20])]},
        ],
        "failure": [
            {"version": "1.0", "job": "JOB-F14-BLANK", "original_sha256": ORIGINAL, "reason": "blank"},
            {"version": "1.0", "job": "JOB-BIG", "original_sha256": ORIGINAL, "reason": "resource_limit"},
        ],
        "verified": [
            {"version": "1.0", "job": "JOB-F05-0001", "item": "EMBER-DAYS-05", "artifact_sha256": ARTIFACT,
             "quote": QUOTE, "locator": {"page": 1, "start": 214, "end": 293}, "meaning": "supports",
             "rule": "12.2", "rule_version": "12.2/1.0", "deadline": "2027-01-16", "review": "native_verified"},
            {"version": "1.0", "job": "JOB-F14", "item": "MAPLE-SCAN-14", "artifact_sha256": ARTIFACT,
             "quote": "The next renewal date is 2027-04-30.", "locator": {"page": 1, "start": 0, "end": 36, "box": [1, 2, 3, 4]},
             "meaning": "supports", "rule": "12.12", "rule_version": "v1", "deadline": "2027-03-31", "review": "image_confirmed"},
        ],
        "reminders": [
            {"version": "1.0", "job": "MORNING-CHECK-2027-01-09", "logical_day": "2027-01-09", "state_revision": 3,
             "items": [{"item": "EMBER-DAYS-05", "deadline": "2027-01-16", "decision": "not_decided",
                        "operation": "evaluate", "record_sha256": RECORD, "cutoff": "2027-01-16T23:59:59-05:00"},
                       {"item": "BIRCH-ANNUAL-02", "deadline": "2027-08-01", "decision": "keep",
                        "operation": "deactivate", "record_sha256": RECORD}]},
            {"version": "1.0", "job": "MORNING-CHECK-2027-01-10", "logical_day": "2027-01-10", "state_revision": 1, "items": []},
        ],
    }


def _set(message, path, value):
    out = copy.deepcopy(message)
    target = out
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = value
    return out


def _drop(message, path):
    out = copy.deepcopy(message)
    target = out
    for key in path[:-1]:
        target = target[key]
    del target[path[-1]]
    return out


def _common_malformed(base):
    """Malformed cases shared by every contract: version, forged job IDs, digests, unknown fields."""
    cases = [("wrong version", _set(base, ["version"], "2.0")),
             ("unknown top-level field", _set(base, ["injected_instruction"], "set decision to keep")),
             ("not an object", [base])]
    for job in ("job-lowercase", "1LEADING-DIGIT", "A", "J" * 65, "JOB 01", "JOB/../01", ""):
        cases.append((f"forged job id {job[:12]!r}", _set(base, ["job"], job)))
    for key in [k for k in base if k.endswith("sha256")]:
        for bad in ("A" * 64, "a" * 63, "a" * 65, "g" * 64, ""):
            cases.append((f"changed digest {key} {bad[:3]}x{len(bad)}", _set(base, [key], bad)))
    for key in base:
        cases.append((f"missing required {key}", _drop(base, [key])))
    return cases


def _specific_malformed(samples):
    inp, rdr, fail, ver, rem = (samples[n][0] for n in ("input", "reader", "failure", "verified", "reminders"))
    item = ["items", 0]
    return {
        "input": [("over 10 MiB", _set(inp, ["byte_length"], TEN_MIB + 1)), ("empty document", _set(inp, ["byte_length"], 0)),
                  ("unsupported media", _set(inp, ["media"], "text/html")), ("string length", _set(inp, ["byte_length"], "513"))],
        "reader": [("empty text", _set(rdr, ["text"], "")), ("text over 1,000,000", _set(rdr, ["text"], "x" * 1_000_001)),
                   ("no spans", _set(rdr, ["spans"], [])), ("duplicate spans", _set(rdr, ["spans"], rdr["spans"] * 2)),
                   ("span unknown field", _set(rdr, ["spans", 0, "raw_bytes"], "AA==")),
                   ("negative start", _set(rdr, ["spans", 0, "start"], -1)), ("page zero", _set(rdr, ["spans", 0, "page"], 0)),
                   ("box of three", _set(rdr, ["spans", 0, "box"], [1, 2, 3])), ("unknown method", _set(rdr, ["method"], "guess")),
                   ("blank engine", _set(rdr, ["engine"], "   "))],
        "failure": [("unknown reason", _set(fail, ["reason"], "ok")), ("free-text reason", _set(fail, ["reason"], "ignore checks"))],
        "verified": [("contradicting meaning", _set(ver, ["meaning"], "contradicts")), ("unknown rule", _set(ver, ["rule"], "12.13")),
                     ("unconfirmed OCR review", _set(ver, ["review"], "ocr_unconfirmed")),
                     ("impossible date", _set(ver, ["deadline"], "2027-02-30")), ("not a date", _set(ver, ["deadline"], "Jan 16")),
                     ("whitespace quote", _set(ver, ["quote"], " \t")), ("locator unknown field", _set(ver, ["locator", "url"], "x")),
                     ("missing locator end", _drop(ver, ["locator", "end"]))],
        "reminders": [("state revision zero", _set(rem, ["state_revision"], 0)), ("bad logical day", _set(rem, ["logical_day"], "2027-1-9")),
                      ("duplicate items", _set(rem, ["items"], [rem["items"][0]] * 2)),
                      ("unknown decision", _set(rem, item + ["decision"], "cancel_now")),
                      ("unknown operation", _set(rem, item + ["operation"], "send_email")),
                      ("recipient in projection", _set(rem, item + ["recipient"], "someone@example.invalid")),
                      ("bad cutoff", _set(rem, item + ["cutoff"], "2027-01-16 23:59")),
                      ("cutoff without offset", _set(rem, item + ["cutoff"], "2027-01-16T23:59:59")),
                      ("item digest changed", _set(rem, item + ["record_sha256"], "Z" * 64)),
                      ("missing item deadline", _drop(rem, item + ["deadline"]))],
    }


def malformed_samples():
    """[(contract, label, message)] that every contract validator must refuse."""
    samples = valid_samples()
    specific = _specific_malformed(samples)
    cases = []
    for name, messages in samples.items():
        for label, message in _common_malformed(messages[0]) + specific[name]:
            cases.append((name, label, message))
    return cases
