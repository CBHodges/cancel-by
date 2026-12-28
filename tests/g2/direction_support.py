"""Money direction test helpers: synthetic customer/vendor/NDA texts and an owner workspace that holds them."""

from cancelby_core.pipeline import runs
from web_support import build, login

OWNER = ("Northwind Advisory LLC", "Northwind")

CONSULTING = b"""SYNTHETIC DEMONSTRATION DOCUMENT - NOT A REAL CONTRACT
Company: Harbor Lantern Demo Co.
Consulting Services Agreement between Harbor Lantern Demo Co. (the "Client") and Northwind Advisory LLC
(the "Consultant").
Client shall pay Consultant a retainer fee of $2,000 per month.
This agreement renews automatically every calendar month on day 1. The next renewal date is 2027-03-01.
Cancellation notice must be received 30 calendar days before the renewal date.
"""

NDA = b"""SYNTHETIC DEMONSTRATION DOCUMENT - NOT A REAL CONTRACT
Company: Quiet Harbor Demo Inc.
Mutual Non-Disclosure Agreement between Quiet Harbor Demo Inc. and Northwind Advisory LLC.
Each party keeps the other's confidential information private.
"""


def ingest(agent, data, name):
    """Owner upload of synthetic bytes through the real agent path; returns the new item id."""
    before = {i["id"] for i in agent.items.items()}
    runs.upload(agent, data, name)
    return next(i["id"] for i in agent.items.items() if i["id"] not in before)


def workspace(tmp_path, owner=OWNER):
    """(client, app, csrf headers, {name: item id}) for F05/F10/F11/F13 plus a consulting deal and an NDA."""
    client, app, creds = build(tmp_path, ids=("F05", "F10", "F11", "F13"))
    agent = app.state.agent
    agent.settings.owner_names = owner
    ids = {"consulting": ingest(agent, CONSULTING, "consulting.txt"), "nda": ingest(agent, NDA, "nda.txt")}
    ids["ember"] = next(i["id"] for i in agent.items.items() if i["company"] == "Ember Vale Demo Ltd.")
    return client, app, login(client, creds), ids
