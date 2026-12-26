"""Owner inbox route: read-only AgentMail sync (POST /api/inbox/sync) with session + CSRF protection."""

from fastapi import APIRouter, Depends, Request

from .auth import require_csrf

router = APIRouter()


@router.post("/api/inbox/sync")
def inbox_sync(request: Request, session=Depends(require_csrf)):
    """Poll the AgentMail connector for new mail; reports status not_connected when it is not attached."""
    return request.app.state.sync.inbox_now()
