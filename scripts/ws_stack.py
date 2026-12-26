"""Walking Skeleton stack builder: wires core (HTTP app), reader (quarantine process) and notifier locally.

All adapters are the local/simulated ones; credentials are random per run and exist only in memory.
"""

import hashlib
import secrets
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
for _sprite in ("core", "notifier", "reader"):
    _path = str(ROOT / "sprites" / _sprite)
    if _path not in sys.path:
        sys.path.insert(0, _path)

from fastapi.testclient import TestClient  # noqa: E402

from cancelby_core.clock import Clock  # noqa: E402
from cancelby_core.connectors.box import LocalBoxFolder  # noqa: E402
from cancelby_core.connectors.reader_client import LocalQuarantineReader  # noqa: E402
from cancelby_core.extraction.offline import OfflineExtractor  # noqa: E402
from cancelby_core.pipeline.agent import Agent  # noqa: E402
from cancelby_core.settings import CoreSettings  # noqa: E402
from cancelby_core.storage.db import Database  # noqa: E402
from cancelby_core.web.app import create_app  # noqa: E402
from cancelby_core.web.auth import hash_password  # noqa: E402
from cancelby_notifier.box_log import LocalBoxLog  # noqa: E402
from cancelby_notifier.calendar_events import LocalSimulatedCalendar  # noqa: E402
from cancelby_notifier.core_client import CoreProjectionClient  # noqa: E402
from cancelby_notifier.gmail import LocalSimulatedGmail  # noqa: E402
from cancelby_notifier.settings import NotifierSettings  # noqa: E402
from cancelby_notifier.store import NotifierStore  # noqa: E402

OWNER_DEMO_ADDRESS = "owner-demo@cancelby-demo.example.invalid"
FIXTURE_FILES = {"F05": "originals/F05_thirty_days.txt", "WS01": "outside_kg/WS01_walking_skeleton.txt"}


def build_core(workdir, fixture_ids, as_of):
    """Core agent + FastAPI app over a simulated Box folder holding only the chosen fixtures."""
    owner_secret, notifier_secret = secrets.token_urlsafe(16), secrets.token_urlsafe(24)
    settings = CoreSettings(data_dir=workdir / "core", as_of=as_of, secure_cookies=False,
                            owner_password_hash=hash_password(owner_secret, iterations=2000),
                            notifier_token_sha256=hashlib.sha256(notifier_secret.encode()).hexdigest())
    box = LocalBoxFolder(ROOT / "fixtures", workdir / "box-outbox", names=[FIXTURE_FILES[f] for f in fixture_ids])
    agent = Agent(Database(workdir / "core" / "core.sqlite3"), Clock(as_of=as_of), settings,
                  LocalQuarantineReader(workdir / "quarantine"), OfflineExtractor(), box)
    app = create_app(settings, agent=agent)
    client = TestClient(app, base_url="http://core.internal")
    csrf = client.post("/api/login", json={"password": owner_secret}).json()["csrf"]
    return {"agent": agent, "client": client, "csrf": csrf, "notifier_secret": notifier_secret, "app": app}


def build_notifier(workdir, core):
    """Notifier wired to core over authenticated HTTP, with simulated Gmail/Calendar/Box adapters."""
    settings = NotifierSettings(data_dir=workdir / "notifier", contracts_dir=ROOT / "contracts",
                                owner_demo_email=OWNER_DEMO_ADDRESS, calendar_id="cancelby-demo-calendar",
                                feature_gmail=True, feature_calendar=True,
                                dashboard_url="http://core.internal/")
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    return {
        "settings": settings,
        "store": NotifierStore(settings.data_dir / "notifier.sqlite3"),
        "core": CoreProjectionClient("http://core.internal", core["notifier_secret"], client=core["client"]),
        "gmail": LocalSimulatedGmail(settings.data_dir / "gmail-outbox.json", OWNER_DEMO_ADDRESS),
        "calendar": LocalSimulatedCalendar(settings.data_dir / "calendar.json", settings.calendar_id),
        "box_log": LocalBoxLog(workdir / "box-outbox" / "reminder-log"),
    }
