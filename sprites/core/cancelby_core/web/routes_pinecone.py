"""Ask Your Contracts routes: owner semantic search (Pinecone or local fallback) and the public demo variant."""

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel

from . import contract_records
from .demo_search import DemoSearch
from .auth import require_csrf

router = APIRouter()
MAX_QUESTION = 500
DEMO_SEARCH = DemoSearch()


class AskIn(BaseModel):
    question: str = ""
    top_k: int = 5


def _validated(body):
    question = (body.question or "").strip()
    if not question or len(question) > MAX_QUESTION:
        raise HTTPException(status_code=400, detail=f"question must be 1 to {MAX_QUESTION} characters")
    return question, max(1, min(10, int(body.top_k)))


def _enabled(request):
    if not request.app.state.settings.feature_pinecone:
        raise HTTPException(status_code=503, detail="Ask Your Contracts (Pinecone) is turned off")
    return request.app.state.pinecone


@router.post("/api/contracts/ask")
def ask(body: AskIn, request: Request, session=Depends(require_csrf)):
    """Owner question over every stored contract; cites matching items with their proof quotes."""
    pinecone = _enabled(request)
    question, top_k = _validated(body)
    records = contract_records.agent_records(request.app.state.agent)
    return pinecone.ask(question, records, top_k)


@router.post("/api/demo/contracts/ask")
def demo_ask(body: AskIn, request: Request):
    """Public judge-demo question over synthetic demo contracts only; no login required."""
    pinecone = _enabled(request)
    question, top_k = _validated(body)
    records, _, _ = contract_records.demo_corpus(request.app.state)
    return DEMO_SEARCH.ask(pinecone, question, records, top_k)
