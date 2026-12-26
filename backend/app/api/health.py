"""Health and system-status endpoint."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from backend.app.api.dependencies import get_container
from backend.app.core.container import AppContainer
from backend.app.domain.models import ConflictStatus, DocumentStatus
from backend.app.schemas.common import ActivityEventDTO, HealthResponse

router = APIRouter(tags=["health"])


@router.get("/health", response_model=HealthResponse)
def get_health(container: AppContainer = Depends(get_container)) -> HealthResponse:
    docs = container.metadata_store.list_documents()
    indexed = sum(1 for d in docs if d.status == DocumentStatus.INDEXED)
    conflicts = container.metadata_store.list_conflicts()
    open_conflicts = sum(1 for c in conflicts if c.status == ConflictStatus.NEEDS_REVIEW)
    resolved_conflicts = sum(1 for c in conflicts if c.status == ConflictStatus.RESOLVED)
    activity = container.metadata_store.list_activity(limit=15)
    vector_health = container.vector_store.health_check()

    return HealthResponse(
        status="ok" if vector_health.get("status") == "ok" else "degraded",
        app_name=container.settings.app_name,
        total_documents=len(docs),
        indexed_documents=indexed,
        total_chunks=vector_health.get("active_chunks", 0),
        open_conflicts=open_conflicts,
        resolved_conflicts=resolved_conflicts,
        vector_db=vector_health,
        embedding_model=container.embedder.status_info,
        llm_model=container.llm_generator.status_info,
        recent_activity=[
            ActivityEventDTO(
                event_id=e.event_id,
                event_type=e.event_type,
                document_id=e.document_id,
                document_name=e.document_name,
                message=e.message,
                created_at=e.created_at,
            )
            for e in activity
        ],
    )
