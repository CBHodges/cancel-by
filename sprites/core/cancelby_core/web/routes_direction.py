"""Owner money-direction toggle: POST /api/items/{item_id}/direction (signed-in owner with a CSRF header only).

Body {"direction": "paying" | "earning" | "neutral" | "auto"}; "auto" clears the override. Responds with the
item's new direction and the recalculated Money Out / Money In summary. 401 signed out, 403 bad CSRF,
404 unknown item, 422 invalid value. Direction is display-only, so the state revision is not bumped.
"""

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict

from ..pricing import direction_rollup
from . import views
from .auth import require_csrf

router = APIRouter()


class DirectionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    direction: Literal["paying", "earning", "neutral", "auto"]


@router.post("/api/items/{item_id}/direction")
def set_direction(item_id: str, body: DirectionIn, request: Request, session=Depends(require_csrf)):
    """Store or clear the owner's override, then return the effective direction and the split summary."""
    agent = request.app.state.agent
    if agent.items.item(item_id) is None:
        raise HTTPException(status_code=404, detail="no such item")
    if body.direction == "auto":
        agent.directions.clear(item_id)
    else:
        agent.directions.put(item_id, body.direction)
    rows = views.toc(agent)
    row: dict = next((r for r in rows if r["item"] == item_id), {})
    current = {key: value for key, value in row.items() if key.startswith("direction")}
    return {"ok": True, "item": item_id, **current, "summary": direction_rollup.split(rows)}
