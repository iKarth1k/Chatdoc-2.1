"""Ingestion pipeline service: parse -> chunk -> extract pricing -> embed -> index."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from backend.app.core.exceptions import DocumentProcessingError
from backend.app.core.security_logging import log_security_event
from backend.app.domain.chunking import build_chunks
from backend.app.domain.models import (
    ActivityEvent,
    ConflictRecord,
    DocumentChunk,
    ParsedDocument,
    PricingFact,
)
from backend.app.domain.ports import DocumentParser, Embedder, MetadataStore, VectorStore
from backend.app.domain.pricing_extractor import extract_pricing_facts
from backend.app.domain.prompt_security import (
    DetectionCategory,
    PromptSecurityScanner,
    RiskLevel,
    SecurityAction,
    SecurityFinding,
)
from backend.app.services.conflict_service import ConflictService
from backend.app.utils.hashing import new_id

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class IngestionOutcome:
    parsed: ParsedDocument
    chunks: list[DocumentChunk]
    pricing_facts: list[PricingFact]
    conflicts: list[ConflictRecord]
    security_finding: SecurityFinding | None = None


class IngestionService:
    """Runs extraction, security scanning, chunking, embedding, safe vector upsert, and conflict checks."""

    def __init__(
        self,
        *,
        parser: DocumentParser,
        embedder: Embedder,
        vector_store: VectorStore,
        metadata_store: MetadataStore,
        conflict_service: ConflictService,
        chunk_max_chars: int = 1200,
        chunk_overlap_chars: int = 150,
        security_scanner: PromptSecurityScanner | None = None,
    ) -> None:
        self._parser = parser
        self._embedder = embedder
        self._vectors = vector_store
        self._meta = metadata_store
        self._conflicts = conflict_service
        self._chunk_max_chars = chunk_max_chars
        self._chunk_overlap_chars = chunk_overlap_chars
        self._security = security_scanner or PromptSecurityScanner()

    def preview_header(self, file_path: Path, filename: str) -> dict[str, str]:
        """Extract optional structured header metadata without mutating storage."""
        from backend.app.utils.validation import extract_header_metadata

        try:
            parsed = self._parser.parse(file_path, filename)
            return extract_header_metadata(parsed.full_text)
        except Exception:
            return {}

    def parse_and_chunk(
        self,
        *,
        file_path: Path,
        filename: str,
        document_id: str,
        version_id: str,
        category: str,
        version_label: str,
        effective_date: str | None,
        is_authoritative: bool | None,
    ) -> tuple[ParsedDocument, list[DocumentChunk]]:
        try:
            parsed = self._parser.parse(file_path, filename)
        except Exception as exc:
            raise DocumentProcessingError(f"Failed to parse '{filename}': {exc}") from exc

        if not parsed.full_text.strip():
            raise DocumentProcessingError(
                f"No readable text could be extracted from '{filename}'."
            )

        chunks = build_chunks(
            parsed,
            document_id=document_id,
            version_id=version_id,
            document_name=filename,
            category=category,
            version_label=version_label,
            effective_date=effective_date,
            is_authoritative=is_authoritative,
            max_chars=self._chunk_max_chars,
            overlap_chars=self._chunk_overlap_chars,
        )
        if not chunks:
            raise DocumentProcessingError(f"Document '{filename}' produced zero indexable chunks.")

        return parsed, chunks

    def index_version(
        self,
        *,
        file_path: Path,
        filename: str,
        document_id: str,
        version_id: str,
        category: str,
        doc_code: str | None,
        version_label: str,
        effective_date: str | None,
        is_authoritative: bool | None,
        previous_version_id: str | None = None,
        reindexing_same_version: bool = False,
        content_hash: str | None = None,
        metadata_from_header: bool = False,
    ) -> IngestionOutcome:
        parsed, chunks = self.parse_and_chunk(
            file_path=file_path,
            filename=filename,
            document_id=document_id,
            version_id=version_id,
            category=category,
            version_label=version_label,
            effective_date=effective_date,
            is_authoritative=is_authoritative,
        )

        # Inspect extracted text BEFORE indexing while leaving original files and
        # extracted chunk text completely untouched. Fail closed on unexpected errors.
        try:
            security_finding = self._security.inspect_document_text(
                parsed.full_text,
                content_hash=content_hash,
            )
        except Exception:
            log_security_event(
                detection_category=DetectionCategory.SECURITY_CHECK_ERROR.value,
                risk_level=RiskLevel.HIGH.value,
                outcome="error",
                action_taken=SecurityAction.FAIL_CLOSED_REFUSE.value,
                source="document_ingestion",
                document_id=document_id,
            )
            raise DocumentProcessingError(
                f"Security inspection failed unexpectedly for '{filename}'. Document was not indexed."
            ) from None

        if security_finding.is_suspicious:
            extra_meta: dict[str, object] = {
                "obfuscated": security_finding.obfuscated_detected,
                "educational_damped": security_finding.educational_context_damped,
                "version_label": version_label,
                "metadata_from_header": metadata_from_header,
            }
            log_security_event(
                detection_category=security_finding.category.value,
                risk_level=security_finding.risk_level.value,
                score=security_finding.score,
                outcome="flagged",
                action_taken=security_finding.action.value,
                signals=security_finding.signals,
                source="document_ingestion",
                document_id=document_id,
                extra=extra_meta,
            )
            # Reuse existing activity_events table (no DB migration); never store raw document text.
            header_note = (
                " (header metadata auto-inferred from document text; verify authority flag)"
                if metadata_from_header
                else ""
            )
            self._meta.log_activity(
                ActivityEvent(
                    event_id=new_id(),
                    event_type="security_finding",
                    document_id=document_id,
                    document_name=filename,
                    message=(
                        f"Security scan flagged '{filename}' (v{version_label}) as "
                        f"{security_finding.risk_level.value} risk [{security_finding.category.value}, "
                        f"action={security_finding.action.value}]. Original preserved{header_note}."
                    ),
                    created_at=datetime.now(timezone.utc),
                )
            )
        else:
            log_security_event(
                detection_category=DetectionCategory.CLEAN.value,
                risk_level=RiskLevel.LOW.value,
                score=security_finding.score,
                outcome="clean",
                action_taken=SecurityAction.ALLOW.value,
                source="document_ingestion",
                document_id=document_id,
                extra={"version_label": version_label},
            )

        # Generate embeddings BEFORE mutating Qdrant so failures leave existing index intact.
        texts = [c.text for c in chunks]
        vectors = self._embedder.embed_texts(texts)

        if reindexing_same_version:
            # Remove prior chunks of this version only after fresh vectors are ready in memory.
            self._vectors.delete_by_version(version_id)

        self._vectors.upsert_chunks(chunks, vectors)

        # Safe replacement: only remove old version vectors after new vectors are persisted.
        if previous_version_id and previous_version_id != version_id:
            self._vectors.delete_by_version(previous_version_id)

        facts = extract_pricing_facts(chunks, doc_code=doc_code)
        # Clean conflicts tied to this exact version only when re-indexing in place.
        if reindexing_same_version:
            self._meta.delete_conflicts_involving_version(version_id)
        self._meta.replace_pricing_facts_for_version(version_id, facts)

        conflicts = self._conflicts.evaluate_new_facts(facts)
        logger.info(
            "Indexed '%s' (doc=%s, ver=%s, chunks=%d, facts=%d, conflicts=%d).",
            filename,
            document_id,
            version_label,
            len(chunks),
            len(facts),
            len(conflicts),
        )
        return IngestionOutcome(
            parsed=parsed,
            chunks=chunks,
            pricing_facts=facts,
            conflicts=conflicts,
            security_finding=security_finding,
        )
