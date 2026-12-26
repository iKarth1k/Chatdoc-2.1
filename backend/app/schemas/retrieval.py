"""Pydantic schemas for GET /api/retrieval/{request_id}."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from pydantic import BaseModel


class RetrievalSnapshotResponse(BaseModel):
    request_id: str
    query: str
    supported: bool
    refusal_reason: str | None = None
    top_score: float
    lexical_overlap: float
    keyword_matches: int
    chunks: list[dict[str, Any]]
    conflicts_referenced: list[str]
    created_at: datetime
