"""Notifier-facing endpoints: authenticated fresh reminder projection and morning-run reports."""

from datetime import date

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from ..pipeline import state
from .auth import require_notifier

router = APIRouter()


class RunReport(BaseModel):
    run_key: str = Field(pattern=r"^morning-check:\d{4}-\d{2}-\d{2}$")
    logical_date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    status: str = Field(pattern=r"^(completed|partial|failed|duplicate|locked)$")
    trigger: str = Field(pattern=r"^(schedule|catch_up|manual_demo)$")
    finished_at: str = Field(min_length=10, max_length=40)


@router.get("/api/notifier/projection")
def projection(request: Request, logical_day: str, sync: bool = False, auth=Depends(require_notifier)):
    """Reminder projection for one Eastern logical day; sync=true first picks up new Box files."""
    try:
        day = date.fromisoformat(logical_day)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="logical_day must be YYYY-MM-DD") from exc
    agent = request.app.state.agent
    if sync:
        request.app.state.sync.run_now()
    state.recompute(agent)
    return state.projection(agent, day)


@router.post("/api/notifier/runs")
def report(body: RunReport, request: Request, auth=Depends(require_notifier)):
    """Store a morning-run report for the last-successful-run indicator."""
    if body.status in ("completed", "partial", "failed"):
        request.app.state.agent.ops.record_notifier_run(body.model_dump())
    return {"ok": True}
