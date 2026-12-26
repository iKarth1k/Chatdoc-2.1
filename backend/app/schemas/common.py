"""Shared API DTOs (error envelope and health response)."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel, Field


class ErrorBody(BaseModel):
    code: str
    message: str
    details: dict[str, Any] = Field(default_factory=dict)
    request_id: str | None = None


class ErrorResponse(BaseModel):
    error: ErrorBody


class ActivityEventDTO(BaseModel):
    event_id: str
    event_type: str
    document_id: str | None = None
    document_name: str | None = None
    message: str
    created_at: datetime


class HealthResponse(BaseModel):
    status: str
    app_name: str
    total_documents: int
    indexed_documents: int
    total_chunks: int
    open_conflicts: int
    resolved_conflicts: int
    vector_db: dict[str, Any]
    embedding_model: dict[str, Any]
    llm_model: dict[str, Any]
    recent_activity: list[ActivityEventDTO]
