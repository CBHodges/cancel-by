"""Calendar routes: tokenized no-login .ics subscription feed, owner per-item .ics download and token rotation."""

from fastapi import APIRouter, Depends, HTTPException, Request, Response

from ..calendar_feed import entries, feed_token, ics_events
from .auth import require_csrf, require_owner
from .feed_url import feed_url

router = APIRouter()
ICS_MEDIA = "text/calendar; charset=utf-8"


def _ics(body, filename, disposition):
    return Response(content=body.encode("utf-8"), media_type=ICS_MEDIA,
                    headers={"Content-Disposition": f'{disposition}; filename="{filename}"'})


@router.get("/calendar/{token}.ics")
def feed(token: str, request: Request):
    """Subscription feed for Google Calendar (no login; the high-entropy token is the credential).

    A wrong token gets a plain 404 so the URL space reveals nothing; comparison is constant-time."""
    agent = request.app.state.agent
    if not feed_token.token_matches(agent.ops, token):
        raise HTTPException(status_code=404, detail="Not Found")
    body = ics_events.calendar(entries.all_entries(agent), agent.clock.now())
    return _ics(body, "cancel-by.ics", "inline")


@router.get("/items/{item_id}/calendar.ics")
def item_ics(item_id: str, request: Request, session=Depends(require_owner)):
    """Owner download of one verified deadline as an .ics file (Keep and unresolved items have none)."""
    agent = request.app.state.agent
    entry = entries.item_entry(agent, item_id)
    if entry is None:
        raise HTTPException(status_code=404, detail="no verified calendar deadline for this item")
    body = ics_events.calendar([entry], agent.clock.now())
    return _ics(body, f"cancel-by-{item_id}.ics", "attachment")


@router.post("/api/calendar/rotate")
def rotate(request: Request, session=Depends(require_csrf)):
    """Issue a new feed token; the previous subscription URL stops working immediately."""
    app = request.app.state
    token = feed_token.rotate_token(app.agent.ops)
    return {"feed_url": feed_url(request, token, getattr(app.settings, "public_url", None))}
