"""FastAPI application factory: wires settings, agent, sessions, demo, templates and security headers."""

from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from .. import settings as settings_module
from ..services import build_agent
from . import routes_demo, routes_notifier, routes_owner, routes_pages
from ..pipeline.sync_worker import SyncWorker
from .auth import Sessions
from .demo import DemoRuns

HERE = Path(__file__).resolve().parent
SECURITY_HEADERS = {
    "Content-Security-Policy": "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self'; "
                               "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "X-Frame-Options": "DENY",
    "Cache-Control": "no-store",
}


def create_app(settings=None, agent=None, demo=None):
    """Build the core web app; every collaborator can be injected for tests."""
    settings = settings or settings_module.from_env()
    app = FastAPI(title="Cancel-By", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.settings = settings
    app.state.agent = agent or build_agent(settings)
    app.state.sync = SyncWorker(app.state.agent)
    app.state.sessions = Sessions(app.state.agent.ops, settings.session_ttl_seconds)
    app.state.demo = demo or DemoRuns(settings.fixtures_dir, Path(settings.data_dir) / "demo")
    app.state.templates = Jinja2Templates(directory=str(HERE / "templates"))
    app.mount("/static", StaticFiles(directory=str(HERE / "static")), name="static")
    for module in (routes_pages, routes_owner, routes_notifier, routes_demo):
        app.include_router(module.router)

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        for name, value in SECURITY_HEADERS.items():
            response.headers.setdefault(name, value)
        return response

    return app
