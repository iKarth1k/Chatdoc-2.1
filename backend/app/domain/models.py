"""Pure domain models for ChatDoc 2.1.

Zero I/O, zero FastAPI, and zero ML framework imports belong in this module.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from enum import StrEnum
from typing import Any


class DocumentStatus(StrEnum):
    PENDING = "pending"
    PROCESSING = "processing"
    INDEXED = "indexed"
    FAILED = "failed"
    SUPERSEDED = "superseded"


class ConflictStatus(StrEnum):
    RESOLVED = "resolved"
    NEEDS_REVIEW = "needs_review"


@dataclass(slots=True)
class ParsedBlock:
    """Logical text unit extracted from a document while preserving structure."""

    text: str
    section: str
    page_number: int | None = None
    is_heading: bool = False


@dataclass(slots=True)
class ParsedDocument:
    """Normalized output produced by any format parser."""

    filename: str
    file_type: str
    blocks: list[ParsedBlock]
    page_count: int | None = None

    @property
    def full_text(self) -> str:
        return "\n\n".join(b.text for b in self.blocks if b.text.strip())


@dataclass(slots=True)
class DocumentChunk:
    """Indexable chunk with stable provenance metadata."""

    chunk_id: str
    document_id: str
    version_id: str
    document_name: str
    category: str
    version_label: str
    effective_date: str | None
    is_authoritative: bool | None
    chunk_index: int
    section: str
    page_number: int | None
    text: str


@dataclass(slots=True)
class DocumentRecord:
    """Logical company document tracked across one or more versions."""

    document_id: str
    name: str
    category: str
    doc_code: str | None
    current_version_id: str | None
    current_version_label: str
    effective_date: str | None
    is_authoritative: bool | None
    status: DocumentStatus
    chunk_count: int
    file_type: str
    file_size_bytes: int
    content_hash: str
    page_count: int | None
    last_error: str | None
    created_at: datetime
    updated_at: datetime


@dataclass(slots=True)
class DocumentVersion:
    """Immutable snapshot of an uploaded or replaced document version."""

    version_id: str
    document_id: str
    version_label: str
    filename: str
    stored_path: str
    content_hash: str
    file_type: str
    file_size_bytes: int
    page_count: int | None
    effective_date: str | None
    is_authoritative: bool | None
    status: DocumentStatus
    is_active: bool
    chunk_count: int
    uploaded_at: datetime
    last_error: str | None = None


@dataclass(slots=True)
class PricingFact:
    """Deterministically extracted structured pricing fact from a document version."""

    fact_id: str
    document_id: str
    version_id: str
    document_name: str
    doc_code: str | None
    category: str
    version_label: str
    effective_date: str | None
    is_authoritative: bool | None
    item_key: str
    item_label: str
    currency: str
    amount: float
    billing_cycle: str
    section: str
    page_number: int | None
    raw_passage: str
    extracted_at: datetime


@dataclass(slots=True)
class ConflictRecord:
    """Recorded pricing conflict across two document versions."""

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
    previous_effective_date: str | None
    previous_passage: str
    new_document_id: str
    new_version_id: str
    new_document_name: str
    new_version_label: str
    new_effective_date: str | None
    new_passage: str
    status: ConflictStatus
    authoritative_version_id: str | None
    authoritative_document_name: str | None
    authoritative_amount: float | None
    resolution_reason: str
    detected_at: datetime


@dataclass(slots=True)
class RetrievedChunk:
    """Vector-search hit enriched with its cosine similarity score."""

    chunk_id: str
    document_id: str
    version_id: str
    document_name: str
    category: str
    version_label: str
    effective_date: str | None
    section: str
    page_number: int | None
    text: str
    score: float


@dataclass(slots=True)
class Citation:
    """Source attribution attached to every supported assistant answer."""

    document_id: str
    document_name: str
    version_label: str
    section: str
    page_number: int | None
    score: float
    excerpt: str


@dataclass(slots=True)
class EvidenceDecision:
    """Multi-signal decision from the grounded refusal gate."""

    supported: bool
    top_score: float
    lexical_overlap: float
    keyword_matches: int
    reason: str
    selected_chunks: list[RetrievedChunk] = field(default_factory=list)


@dataclass(slots=True)
class RetrievalSnapshot:
    """Persisted trace of a RAG retrieval run for GET /api/retrieval/{request_id}."""

    request_id: str
    query: str
    supported: bool
    refusal_reason: str | None
    top_score: float
    lexical_overlap: float
    keyword_matches: int
    chunks: list[dict[str, Any]]
    conflicts_referenced: list[str]
    created_at: datetime


@dataclass(slots=True)
class ActivityEvent:
    """Audit event displayed in the Dashboard recent-activity feed."""

    event_id: str
    event_type: str
    document_id: str | None
    document_name: str | None
    message: str
    created_at: datetime


def effective_date_value(raw: str | None) -> date | None:
    if not raw:
        return None
    try:
        return date.fromisoformat(raw[:10])
    except ValueError:
        return None
