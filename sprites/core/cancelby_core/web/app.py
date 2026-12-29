"""FastAPI application factory: wires settings, agent, sessions, demo, partners, templates and security headers."""

from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from .. import settings as settings_module
from ..calendar_feed.feed_token import ensure_token
from ..services import build_agent, default_inbox
from .. import partners
from . import log_redact, routes_calendar, routes_demo, routes_inbox, routes_notifier, routes_owner, routes_pages
from . import demo_samples, routes_deepgram, routes_delete, routes_direction, routes_pinecone, routes_workos
from ..pipeline.sync_worker import SyncWorker
from .auth import Sessions
from .demo import DemoRuns
from .demo_audio import DemoBriefingAudio

HERE = Path(__file__).resolve().parent
SECURITY_HEADERS = {
    "Content-Security-Policy": "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self'; "
                               "connect-src 'self'; media-src 'self' blob:; frame-ancestors 'none'; base-uri 'none'; "
                               "form-action 'self'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "X-Frame-Options": "DENY",
    "Cache-Control": "no-store",
}


def create_app(settings=None, agent=None, demo=None, inbox=None, pinecone=None, deepgram=None):
    """Build the core web app; every collaborator can be injected for tests."""
    settings = settings or settings_module.from_env()
    app = FastAPI(title="Cancel-By", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.settings = settings
    app.state.agent = agent or build_agent(settings)
    ensure_token(app.state.agent.ops)  # calendar feed token exists from first boot (existing DBs too)
    log_redact.install()
    app.state.inbox = inbox or default_inbox(settings)  # read-only; reports not_connected until attached
    app.state.sync = SyncWorker(app.state.agent, app.state.inbox)
    app.state.sessions = Sessions(app.state.agent.ops, settings.session_ttl_seconds)
    app.state.demo = demo or DemoRuns(settings.fixtures_dir, Path(settings.data_dir) / "demo")
    # synthetic sample contracts: served from the key-matched cache/snapshot, else computed before the first view
    demo_samples.warm(settings.fixtures_dir, cache_dir=Path(settings.data_dir) / "demo")
    app.state.pinecone = pinecone or partners.default_pinecone(settings)  # local fallback until a gateway is attached
    app.state.deepgram = deepgram or partners.default_deepgram(settings)
    app.state.demo_audio = DemoBriefingAudio(Path(settings.data_dir) / "demo" / "briefing_audio")
    app.state.templates = Jinja2Templates(directory=str(HERE / "templates"))
    app.state.templates.env.globals["partner_status"] = lambda: partners.status(app.state)
    app.mount("/static", StaticFiles(directory=str(HERE / "static")), name="static")
    for module in (routes_pages, routes_owner, routes_delete, routes_direction, routes_inbox, routes_calendar, routes_notifier,
                   routes_demo, routes_pinecone, routes_deepgram, routes_workos):
        app.include_router(module.router)

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        for name, value in SECURITY_HEADERS.items():
            response.headers.setdefault(name, value)
        return response

    return app
