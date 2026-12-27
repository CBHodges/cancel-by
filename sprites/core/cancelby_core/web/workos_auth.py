"""WorkOS AuthKit helpers: configuration check, authorize URL and authorization-code exchange.

The WorkOS API key is sent only to the WorkOS authenticate endpoint; it is never logged, rendered
or returned to a browser.
"""

from urllib.parse import urlencode

import httpx

AUTHORIZE_URL = "https://api.workos.com/user_management/authorize"
AUTHENTICATE_URL = "https://api.workos.com/user_management/authenticate"


class WorkOSAuthError(RuntimeError):
    """The WorkOS code exchange failed or returned no usable user."""


def is_configured(settings):
    """True only when WorkOS is enabled and both the client id and API key are present."""
    return bool(getattr(settings, "feature_workos", False) and getattr(settings, "workos_client_id", None)
                and getattr(settings, "workos_api_key", None))


def build_authorize_url(settings, redirect_uri, state):
    """AuthKit hosted sign-in URL for this client, redirect URI and anti-forgery state."""
    query = {"client_id": settings.workos_client_id, "redirect_uri": redirect_uri, "response_type": "code",
             "provider": "authkit", "state": state}
    return f"{AUTHORIZE_URL}?{urlencode(query)}"


def exchange_code(settings, code, client=None, timeout=15.0):
    """Exchange an authorization code for the WorkOS user dict; raises WorkOSAuthError on any failure."""
    body = {"client_id": settings.workos_client_id, "client_secret": settings.workos_api_key,
            "grant_type": "authorization_code", "code": code}
    http = client or httpx.Client(timeout=timeout)
    try:
        response = http.post(AUTHENTICATE_URL, json=body)
        if response.status_code >= 400:
            raise WorkOSAuthError(f"WorkOS authenticate returned HTTP {response.status_code}")
        user = response.json().get("user")
    except (httpx.HTTPError, ValueError, AttributeError) as exc:
        raise WorkOSAuthError(f"WorkOS authenticate failed: {type(exc).__name__}") from exc
    finally:
        if http is not client:
            http.close()
    if not isinstance(user, dict) or not user.get("email"):
        raise WorkOSAuthError("WorkOS returned no user email")
    return user
