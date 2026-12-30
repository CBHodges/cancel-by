"""Optional WorkOS AuthKit sign-in: redirect to hosted login, verify state, then open a normal owner session."""

import hmac
import secrets

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import RedirectResponse

from . import workos_auth
from .auth import COOKIE
from .feed_url import checked_host

router = APIRouter()
STATE_COOKIE = "cb_workos_state"
STATE_MAX_AGE = 600


def _settings_or_404(request):
    settings = request.app.state.settings
    if not workos_auth.is_configured(settings):
        raise HTTPException(status_code=404, detail="WorkOS sign-in is not enabled")
    return settings


def _redirect_uri(request, settings):
    """WORKOS_REDIRECT_URI, else CANCELBY_PUBLIC_URL; only local mode may derive it from a validated Host."""
    if settings.workos_redirect_uri:
        return settings.workos_redirect_uri
    public_url = getattr(settings, "public_url", None)
    if public_url:
        return f"{public_url.rstrip('/')}/auth/workos/callback"
    if getattr(settings, "mode", "local") == "live":
        raise HTTPException(status_code=503, detail="WorkOS sign-in needs WORKOS_REDIRECT_URI or "
                                                    "CANCELBY_PUBLIC_URL in live mode")
    checked_host(request)
    return str(request.url_for("workos_callback"))


@router.get("/auth/workos/login")
def workos_login(request: Request):
    """Start AuthKit sign-in with a fresh state value bound to a short-lived HttpOnly cookie."""
    settings = _settings_or_404(request)
    state = secrets.token_urlsafe(24)
    redirect_uri = _redirect_uri(request, settings)
    response = RedirectResponse(workos_auth.build_authorize_url(settings, redirect_uri, state), status_code=302)
    response.set_cookie(STATE_COOKIE, state, httponly=True, samesite="lax", secure=settings.secure_cookies,
                        max_age=STATE_MAX_AGE)
    return response


def _verified_user(request, settings, code):
    try:
        user = workos_auth.exchange_code(settings, code, getattr(request.app.state, "workos_client", None))
    except workos_auth.WorkOSAuthError as exc:
        raise HTTPException(status_code=401, detail="WorkOS sign-in failed") from exc
    if user.get("email_verified") is not True:  # strict: False, None, missing and "true" strings are all refused
        raise HTTPException(status_code=403, detail="this account's email address is not verified")
    allowed = tuple(settings.workos_allowed_emails or ())
    if not allowed:  # fail closed: an empty allowlist never admits every WorkOS user
        raise HTTPException(status_code=403, detail="WorkOS sign-in has no allowed accounts configured")
    email = str(user.get("email") or "").strip().lower()
    if email not in allowed:
        raise HTTPException(status_code=403, detail="this account is not allowed to sign in")
    return user


@router.get("/auth/workos/callback", name="workos_callback")
def workos_callback(request: Request, code: str = "", state: str = ""):
    """Check state, exchange the code, apply the email allowlist and create the owner session."""
    settings = _settings_or_404(request)
    expected = request.cookies.get(STATE_COOKIE, "")
    if not state or not expected or not code:
        raise HTTPException(status_code=400, detail="missing sign-in state or code")
    if not hmac.compare_digest(state.encode("utf-8"), expected.encode("utf-8")):
        raise HTTPException(status_code=403, detail="sign-in state mismatch")
    _verified_user(request, settings, code)
    request.app.state.sessions.end(request.cookies.get(COOKIE))  # rotate: the prior session row never lingers
    token, _csrf = request.app.state.sessions.create()
    response = RedirectResponse("/", status_code=303)
    response.set_cookie(COOKIE, token, httponly=True, samesite="strict", secure=settings.secure_cookies,
                        max_age=settings.session_ttl_seconds)
    response.delete_cookie(STATE_COOKIE)
    return response
