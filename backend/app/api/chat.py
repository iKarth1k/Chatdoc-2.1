"""Chat RAG endpoint."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from backend.app.api.conflicts import conflict_to_dto
from backend.app.api.dependencies import get_chat_service
from backend.app.schemas.chat import (
    ChatRequest,
    ChatResponse,
    CitationDTO,
    RetrievedPassageDTO,
)
from backend.app.services.chat_service import ChatService

router = APIRouter(tags=["chat"])


@router.post("/chat", response_model=ChatResponse)
def chat(
    payload: ChatRequest,
    service: ChatService = Depends(get_chat_service),
) -> ChatResponse:
    result = service.answer_question(payload.question)
    return ChatResponse(
        request_id=result.request_id,
        answer=result.answer,
        refused=result.refused,
        refusal_reason=result.refusal_reason,
        citations=[
            CitationDTO(
                document_id=c.document_id,
                document_name=c.document_name,
                version_label=c.version_label,
                section=c.section,
                page_number=c.page_number,
                score=c.score,
                excerpt=c.excerpt,
            )
            for c in result.citations
        ],
        conflicts=[conflict_to_dto(c) for c in result.conflicts],
        retrieved_chunks=[
            RetrievedPassageDTO(
                chunk_id=ch.chunk_id,
                document_id=ch.document_id,
                document_name=ch.document_name,
                version_label=ch.version_label,
                effective_date=ch.effective_date,
                section=ch.section,
                page_number=ch.page_number,
                score=round(ch.score, 4),
                text=ch.text,
            )
            for ch in result.retrieved_chunks
        ],
        top_score=result.top_score,
        lexical_overlap=result.lexical_overlap,
        latency_ms=result.latency_ms,
    )
