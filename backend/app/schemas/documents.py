"""Pydantic schemas for document management and versioning endpoints."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel


class PricingFactDTO(BaseModel):
    fact_id: str
    version_id: str
    version_label: str
    effective_date: str | None = None
    is_authoritative: bool | None = None
    item_key: str
    item_label: str
    currency: str
    amount: float
    billing_cycle: str
    section: str
    page_number: int | None = None
    raw_passage: str


class DocumentVersionDTO(BaseModel):
    version_id: str
    document_id: str
    version_label: str
    filename: str
    file_type: str
    file_size_bytes: int
    page_count: int | None = None
    effective_date: str | None = None
    is_authoritative: bool | None = None
    status: str
    is_active: bool
    chunk_count: int
    uploaded_at: datetime
    last_error: str | None = None


class DocumentSummaryDTO(BaseModel):
    document_id: str
    name: str
    category: str
    doc_code: str | None = None
    current_version_id: str | None = None
    current_version_label: str
    effective_date: str | None = None
    is_authoritative: bool | None = None
    status: str
    chunk_count: int
    file_type: str
    file_size_bytes: int
    page_count: int | None = None
    last_error: str | None = None
    created_at: datetime
    updated_at: datetime


class DocumentDetailDTO(DocumentSummaryDTO):
    versions: list[DocumentVersionDTO]
    pricing_facts: list[PricingFactDTO]


class ConflictBriefDTO(BaseModel):
    conflict_id: str
    item_label: str
    currency: str
    previous_amount: float
    new_amount: float
    billing_cycle: str
    status: str
    authoritative_document_name: str | None = None
    authoritative_amount: float | None = None
    resolution_reason: str


class DocumentActionResponse(BaseModel):
    document: DocumentSummaryDTO
    version: DocumentVersionDTO
    pricing_facts_extracted: int
    conflicts_detected: list[ConflictBriefDTO]
    message: str


class DocumentListResponse(BaseModel):
    documents: list[DocumentSummaryDTO]
    total: int
