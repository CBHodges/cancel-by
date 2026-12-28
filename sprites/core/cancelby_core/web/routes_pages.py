"""Server-rendered owner pages: login, dashboard (green/gray Table of Contents) and item evidence view."""

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from ..calendar_feed.feed_token import ensure_token
from ..pricing import direction_rollup, rollup
from . import kpis, views
from .workos_auth import is_configured
from .auth import COOKIE
from .feed_url import feed_url

router = APIRouter()


def _session(request):
    return request.app.state.sessions.lookup(request.cookies.get(COOKIE))


def _render(request, name, context):
    return request.app.state.templates.TemplateResponse(request, name, context)


@router.get("/health")
@router.get("/healthz")
def health():
    """Liveness probe (no data)."""
    return {"ok": True}


@router.get("/login", response_class=HTMLResponse)
def login_page(request: Request):
    """Owner login form."""
    configured = bool(request.app.state.settings.owner_password_hash)
    return _render(request, "login.html", {"title": "Owner login", "configured": configured, "session": None,
                                           "workos_enabled": is_configured(request.app.state.settings)})


@router.get("/", response_class=HTMLResponse)
def dashboard(request: Request):
    """Owner dashboard; unauthenticated visitors are sent to login (the judge demo stays public)."""
    session = _session(request)
    if session is None:
        return RedirectResponse("/login", status_code=303)
    agent, settings = request.app.state.agent, request.app.state.settings
    rows = rollup.sort_rows(views.toc(agent), "deadline")
    return _render(request, "dashboard.html", {
        "title": "Table of Contents", "session": session, "rows": rows, "kpis": kpis.summarize(rows),
        "spend": direction_rollup.split(rows),
        "status": views.status_strip(agent, settings),
        "feed_url": feed_url(request, ensure_token(agent.ops), getattr(settings, "public_url", None))})


@router.get("/items/{item_id}", response_class=HTMLResponse)
def item_page(item_id: str, request: Request):
    """Evidence view: highlighted quotes, axes, decision controls, OCR review and manual values."""
    session = _session(request)
    if session is None:
        return RedirectResponse("/login", status_code=303)
    detail = views.item_detail(request.app.state.agent, item_id)
    if detail is None:
        return HTMLResponse("Not found", status_code=404)
    return _render(request, "item.html", {"title": detail["company"] or item_id, "session": session,
                                          "d": detail})
