"""Reminder projection gate: frozen-contract validation plus freshness, duplicate and day checks."""

import copy
import json
import re
from datetime import datetime
from pathlib import Path

import jsonschema

from .errors import ProjectionRejectedError

_RFC3339 = re.compile(r"^\d{4}-\d{2}-\d{2}[Tt]\d{2}:\d{2}:\d{2}(?:\.\d+)?(?:[Zz]|[+-]\d{2}:\d{2})$")


def _is_datetime(value):
    if not isinstance(value, str):
        return True
    if not _RFC3339.match(value):
        return False
    try:
        datetime.fromisoformat(value.upper().replace("Z", "+00:00"))
    except ValueError:
        return False
    return True


def load_validator(contracts_dir):
    """Draft 2020-12 validator for contracts/reminders.schema.json with date/date-time checks."""
    schema = json.loads((Path(contracts_dir) / "reminders.schema.json").read_text(encoding="utf-8"))
    checker = copy.deepcopy(jsonschema.Draft202012Validator.FORMAT_CHECKER)
    checker.checks("date-time")(_is_datetime)
    jsonschema.Draft202012Validator.check_schema(schema)
    return jsonschema.Draft202012Validator(schema, format_checker=checker)


def validate_projection(projection, *, logical_day, validator, store, run_key=None):
    """Raise ProjectionRejectedError unless the projection is valid, fresh and for this day.

    A job already accepted by this same run key (an interrupted run being taken over) may be accepted again.
    """
    if not isinstance(projection, dict) or next(validator.iter_errors(projection), None) is not None:
        raise ProjectionRejectedError("schema_invalid")
    if projection["logical_day"] != logical_day.isoformat():
        raise ProjectionRejectedError("logical_day_mismatch")
    accepted_by = store.projection_run(projection["job"])
    if accepted_by is not None and (run_key is None or accepted_by != run_key):
        raise ProjectionRejectedError("duplicate_job")
    latest = store.max_state_revision()
    if latest is not None and projection["state_revision"] < latest:
        raise ProjectionRejectedError("stale_state_revision")
    ids = [item["item"] for item in projection["items"]]
    if len(ids) != len(set(ids)):
        raise ProjectionRejectedError("duplicate_item")
    return projection
