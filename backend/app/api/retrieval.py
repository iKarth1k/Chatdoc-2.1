"""Retrieval snapshot inspection endpoint."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from backend.app.api.dependencies import get_container
from backend.app.core.container import AppContainer
from backend.app.core.exceptions import RetrievalNotFoundError
from backend.app.schemas.retrieval import RetrievalSnapshotResponse

router = APIRouter(prefix="/retrieval", tags=["retrieval"])


@router.get("/{request_id}", response_model=RetrievalSnapshotResponse)
def get_retrieval(
    request_id: str,
    container: AppContainer = Depends(get_container),
) -> RetrievalSnapshotResponse:
    snapshot = container.metadata_store.get_retrieval(request_id)
    if snapshot is None:
        raise RetrievalNotFoundError(f"Retrieval snapshot '{request_id}' was not found.")
    return RetrievalSnapshotResponse(
        request_id=snapshot.request_id,
        query=snapshot.query,
        supported=snapshot.supported,
        refusal_reason=snapshot.refusal_reason,
        top_score=snapshot.top_score,
        lexical_overlap=snapshot.lexical_overlap,
        keyword_matches=snapshot.keyword_matches,
        chunks=snapshot.chunks,
        conflicts_referenced=snapshot.conflicts_referenced,
        created_at=snapshot.created_at,
    )
