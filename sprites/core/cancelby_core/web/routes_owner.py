"""Owner JSON API: login/logout, items, decisions, OCR review, manual values, uploads, Box sync, timeline."""

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from ..pipeline import runs, state
from ..settings import MAX_DOCUMENT_BYTES
from ..storage.item_store import ConcurrencyError
from . import contract_records, views
from .auth import COOKIE, require_csrf, require_owner, verify_password
from .client_ip import client_ip

router = APIRouter()


class Login(BaseModel):
    password: str = Field(min_length=1, max_length=256)


class DecisionIn(BaseModel):
    decision: str
    expected_version: int = Field(ge=0)


class ReviewIn(BaseModel):
    artifact_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    confirm: bool = True


class UserValueIn(BaseModel):
    field: str = Field(pattern=r"^[a-z_]{1,40}$")
    value: str = Field(min_length=1, max_length=200)


@router.post("/api/login")
def login(body: Login, request: Request, response: Response):
    """Owner login; sets an HttpOnly SameSite=Strict session cookie and returns the CSRF token."""
    app = request.app.state
    if not app.settings.owner_password_hash:
        raise HTTPException(status_code=503, detail="owner login is not configured")
    ip = client_ip(request, app.settings.trusted_proxies)
    if app.sessions.throttled(ip):
        raise HTTPException(status_code=429, detail="too many attempts")
    if not verify_password(body.password, app.settings.owner_password_hash):
        app.sessions.fail(ip)
        raise HTTPException(status_code=401, detail="invalid credentials")
    app.sessions.end(request.cookies.get(COOKIE))  # rotate: the prior session row never lingers
    token, csrf = app.sessions.create()
    response.set_cookie(COOKIE, token, httponly=True, samesite="strict", secure=app.settings.secure_cookies,
                        max_age=app.settings.session_ttl_seconds)
    return {"ok": True, "csrf": csrf}


@router.post("/api/logout")
def logout(request: Request, response: Response, session=Depends(require_csrf)):
    """End the owner session."""
    request.app.state.sessions.end(request.cookies.get(COOKIE))
    response.delete_cookie(COOKIE)
    return {"ok": True}


@router.get("/api/items")
def list_items(request: Request, session=Depends(require_owner)):
    """Table of Contents plus status strip."""
    agent = request.app.state.agent
    return {"items": views.toc(agent), "status": views.status_strip(agent, request.app.state.settings)}


@router.get("/api/items/{item_id}")
def get_item(item_id: str, request: Request, session=Depends(require_owner)):
    """Item detail with claims, highlights, verified records and history."""
    detail = views.item_detail(request.app.state.agent, item_id)
    if detail is None:
        raise HTTPException(status_code=404, detail="no such item")
    return detail


@router.post("/api/items/{item_id}/decision")
def set_decision(item_id: str, body: DecisionIn, request: Request, session=Depends(require_csrf)):
    """Record Keep / Plan to cancel / Not decided with optimistic concurrency (409 on a stale version)."""
    agent = request.app.state.agent
    if agent.items.item(item_id) is None:
        raise HTTPException(status_code=404, detail="no such item")
    try:
        version = agent.items.set_decision(item_id, body.decision, body.expected_version)
    except ConcurrencyError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    agent.ops.bump_revision()
    return {"decision": body.decision, "version": version}


@router.post("/api/items/{item_id}/review")
def review(item_id: str, body: ReviewIn, request: Request, session=Depends(require_csrf)):
    """Confirm or revoke OCR terms for the exact artifact hash that was displayed."""
    try:
        state.confirm_review(request.app.state.agent, item_id, body.artifact_sha256, body.confirm)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="no scanned item with that id") from exc
    except ValueError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return views.item_detail(request.app.state.agent, item_id)


@router.post("/api/items/{item_id}/user-values")
def add_user_value(item_id: str, body: UserValueIn, request: Request, session=Depends(require_csrf)):
    """Store a manual value labelled 'entered by you'; it never becomes documentary evidence."""
    agent = request.app.state.agent
    if agent.items.item(item_id) is None:
        raise HTTPException(status_code=404, detail="no such item")
    agent.items.add_user_value(item_id, body.field, body.value)
    return {"user_values": agent.items.user_values(item_id)}


@router.post("/api/uploads")
async def upload(request: Request, session=Depends(require_csrf)):
    """Browser upload of raw bytes (X-Filename header); refused above 10 MiB before parsing."""
    declared = request.headers.get("content-length")
    if declared and declared.isdigit() and int(declared) > MAX_DOCUMENT_BYTES:
        raise HTTPException(status_code=413, detail="document exceeds 10 MiB")
    body = bytearray()
    async for chunk in request.stream():
        body += chunk
        if len(body) > MAX_DOCUMENT_BYTES:
            raise HTTPException(status_code=413, detail="document exceeds 10 MiB")
    outcome, run_id = runs.upload(request.app.state.agent, bytes(body), request.headers.get("x-filename", ""))
    contract_records.index_owner_items(request.app.state)  # best effort; never fails the upload
    return {"outcome": outcome, "run_id": run_id}


@router.post("/api/box/sync")
def box_sync(request: Request, wait: bool = True, session=Depends(require_csrf)):
    """Run the agent over the watched Box folder; wait=false returns at once and runs in the background."""
    worker = request.app.state.sync
    if not wait:
        run_id, started = worker.start()
        return {"run_id": run_id, "started": started, "background": True}
    run_id = worker.run_now()
    contract_records.index_owner_items(request.app.state)  # best effort; never fails the sync
    return {"run_id": run_id}


@router.get("/api/timeline")
def timeline(request: Request, run_id: str = "", after: int = 0, session=Depends(require_owner)):
    """Agent Timeline events for a run (latest run when no id is given)."""
    agent = request.app.state.agent
    run_id = run_id or agent.ops.latest_run_id() or ""
    return {"run_id": run_id, "events": agent.ops.events(run_id, after) if run_id else []}
