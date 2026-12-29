"""Owner contract deletion endpoint: DELETE /api/items/{item_id} (signed-in owner with a CSRF header only)."""

from fastapi import APIRouter, Depends, HTTPException, Request

from ..pipeline import deletion
from . import contract_records
from .auth import require_csrf

router = APIRouter()


@router.delete("/api/items/{item_id}")
def delete_item(item_id: str, request: Request, session=Depends(require_csrf)):
    """Remove one contract and everything derived from it; 401 signed out, 403 bad CSRF, 404 unknown."""
    try:
        outcome = deletion.delete_item(request.app.state.agent, item_id)
    except deletion.UnknownItem as exc:
        raise HTTPException(status_code=404, detail="no such item") from exc
    contract_records.remove_owner_item(request.app.state, item_id)  # best effort: drop its Pinecone vector
    contract_records.index_owner_items(request.app.state)  # best effort; never fails the delete
    return {"ok": True, **outcome}
