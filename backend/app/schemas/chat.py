"""Pydantic schemas for chat RAG endpoint."""

from __future__ import annotations

from pydantic import BaseModel, Field

from backend.app.schemas.conflicts import ConflictDTO


class ChatRequest(BaseModel):
    question: str = Field(..., min_length=2, max_length=1500)


class CitationDTO(BaseModel):
    document_id: str
    document_name: str
    version_label: str
    section: str
    page_number: int | None = None
    score: float
    excerpt: str


class RetrievedPassageDTO(BaseModel):
    chunk_id: str
    document_id: str
    document_name: str
    version_label: str
    effective_date: str | None = None
    section: str
    page_number: int | None = None
    score: float
    text: str


class ChatResponse(BaseModel):
    request_id: str
    answer: str
    refused: bool
    refusal_reason: str | None = None
    citations: list[CitationDTO]
    conflicts: list[ConflictDTO]
    retrieved_chunks: list[RetrievedPassageDTO]
    top_score: float
    lexical_overlap: float
    latency_ms: int
