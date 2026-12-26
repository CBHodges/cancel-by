"""Web test helpers: an app over a prepared agent, owner login with a per-test random password."""

import hashlib
import secrets

from fastapi.testclient import TestClient

from cancelby_core.pipeline import runs
from cancelby_core.web.app import create_app
from cancelby_core.web.auth import hash_password
from cancelby_core.web.demo import DemoRuns
from core_support import FIXTURES, make_agent


def build(tmp_path, ids=("F05", "F11"), as_of="2027-01-01", sync=True):
    """Return (client, app, secrets dict) for an owner workspace holding the given fixtures."""
    owner, notifier = secrets.token_urlsafe(12), secrets.token_urlsafe(18)
    agent = make_agent(tmp_path, list(ids), as_of=as_of)
    agent.settings.owner_password_hash = hash_password(owner, iterations=1000)
    agent.settings.notifier_token_sha256 = hashlib.sha256(notifier.encode()).hexdigest()
    if sync:
        runs.box_sync(agent)
    app = create_app(agent.settings, agent=agent, demo=DemoRuns(FIXTURES, tmp_path / "demo"))
    return TestClient(app), app, {"owner": owner, "notifier": notifier}


def login(client, creds):
    """Log in as owner; returns the CSRF header dict."""
    response = client.post("/api/login", json={"password": creds["owner"]})
    assert response.status_code == 200, response.text
    return {"X-CSRF-Token": response.json()["csrf"]}


def bearer(creds):
    """Notifier Authorization header."""
    return {"Authorization": f"Bearer {creds['notifier']}"}
