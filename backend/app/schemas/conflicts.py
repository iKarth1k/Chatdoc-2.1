"""Pydantic schemas for pricing conflict endpoints."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel


class ConflictDTO(BaseModel):
    conflict_id: str
    item_key: str
    item_label: str
    currency: str
    previous_amount: float
    new_amount: float
    billing_cycle: str
    previous_document_id: str
    previous_version_id: str
    previous_document_name: str
    previous_version_label: str
    previous_effective_date: str | None = None
    previous_passage: str
    new_document_id: str
    new_version_id: str
    new_document_name: str
    new_version_label: str
    new_effective_date: str | None = None
    new_passage: str
    status: str
    authoritative_version_id: str | None = None
    authoritative_document_name: str | None = None
    authoritative_amount: float | None = None
    resolution_reason: str
    detected_at: datetime


class ConflictListResponse(BaseModel):
    conflicts: list[ConflictDTO]
    total: int
    resolved_count: int
    needs_review_count: int
