"""Public no-login judge demo routes: page, start a scenario, poll its live Agent Timeline."""

from pathlib import Path

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field

from . import demo_samples, smart_demo
from .demo import SCENARIOS

router = APIRouter()


class DemoStart(BaseModel):
    scenario: str = Field(pattern=r"^[a-z_]{1,40}$")


@router.get("/demo", response_class=HTMLResponse)
def demo_page(request: Request):
    """Judge demo page: pre-computed synthetic sample contracts, scenario buttons and the live Agent Timeline."""
    samples = demo_samples.samples(
        request.app.state.settings.fixtures_dir, cache_dir=Path(request.app.state.settings.data_dir) / "demo")
    return request.app.state.templates.TemplateResponse(
        request, "demo.html", {"scenarios": SCENARIOS, "smart_demo": smart_demo.payload(), "samples": samples,
                               "title": "Judge demo"})


@router.post("/demo/api/runs")
def start(body: DemoStart, request: Request):
    """Start a sandboxed demo run (no login; never touches owner data or external services)."""
    try:
        run_id = request.app.state.demo.start(body.scenario)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail="unknown scenario") from exc
    except RuntimeError as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    return {"run_id": run_id}


@router.get("/demo/api/runs/{run_id}")
def poll(run_id: str, request: Request, after: int = 0):
    """Timeline events since `after` plus the Table of Contents once the run is done."""
    view = request.app.state.demo.view(run_id, after)
    if view is None:
        raise HTTPException(status_code=404, detail="unknown run")
    return view


@router.get("/api/demo/smart-agent")
def smart_agent_showcase():
    """Read-only synthetic showcase of multi-deadline detection, conditional questions and non-contract guard."""
    return smart_demo.payload()
