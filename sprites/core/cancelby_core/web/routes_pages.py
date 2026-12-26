"""Server-rendered owner pages: login, dashboard (green/gray Table of Contents) and item evidence view."""

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse

from . import views
from .auth import COOKIE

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
    return _render(request, "login.html", {"title": "Owner login", "configured": configured, "session": None})


@router.get("/", response_class=HTMLResponse)
def dashboard(request: Request):
    """Owner dashboard; unauthenticated visitors are sent to login (the judge demo stays public)."""
    session = _session(request)
    if session is None:
        return RedirectResponse("/login", status_code=303)
    agent = request.app.state.agent
    return _render(request, "dashboard.html", {
        "title": "Table of Contents", "session": session, "rows": views.toc(agent),
        "status": views.status_strip(agent, request.app.state.settings)})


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
