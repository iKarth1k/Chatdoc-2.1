"""Document lifecycle service: upload, safe replace, re-index, inspect, delete."""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from backend.app.core.exceptions import (
    DocumentNotFoundError,
    DocumentProcessingError,
    DuplicateDocumentError,
)
from backend.app.domain.models import (
    ActivityEvent,
    ConflictRecord,
    DocumentRecord,
    DocumentStatus,
    DocumentVersion,
    PricingFact,
)
from backend.app.domain.ports import FileStore, MetadataStore, VectorStore
from backend.app.services.ingestion_service import IngestionService
from backend.app.utils.hashing import new_id, sha256_bytes
from backend.app.utils.validation import (
    parse_bool_flag,
    parse_iso_date,
    validate_upload,
)

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class UploadResult:
    document: DocumentRecord
    version: DocumentVersion
    conflicts: list[ConflictRecord]
    pricing_facts: list[PricingFact]


class DocumentService:
    """Orchestrates safe document upload, versioned replacement, re-indexing, and removal."""

    def __init__(
        self,
        *,
        metadata_store: MetadataStore,
        vector_store: VectorStore,
        file_store: FileStore,
        ingestion_service: IngestionService,
        max_upload_size_bytes: int,
    ) -> None:
        self._meta = metadata_store
        self._vectors = vector_store
        self._files = file_store
        self._ingestion = ingestion_service
        self._max_upload_size_bytes = max_upload_size_bytes

    def _infer_metadata(
        self,
        *,
        file_path: Path,
        filename: str,
        category: str | None,
        version_label: str | None,
        effective_date: str | None,
        is_authoritative: bool | None,
        doc_code: str | None,
    ) -> tuple[str, str, str | None, bool | None, str | None]:
        """Resolve explicit metadata, falling back to structured header lines inside the file."""
        header = self._ingestion.preview_header(file_path, filename)

        resolved_category = (category or header.get("category") or "general").strip().lower()
        resolved_version = (version_label or header.get("version") or "1.0").strip().lstrip("vV")
        raw_date = effective_date or header.get("effective_date")
        parsed_date = parse_iso_date(raw_date)
        resolved_date = parsed_date.isoformat() if parsed_date else None
        resolved_auth = (
            is_authoritative
            if is_authoritative is not None
            else parse_bool_flag(header.get("authoritative"))
        )
        resolved_code = (doc_code or header.get("document_id") or "").strip() or None
        return resolved_category, resolved_version, resolved_date, resolved_auth, resolved_code

    def upload_document(
        self,
        *,
        filename: str,
        data: bytes,
        category: str | None = None,
        version_label: str | None = None,
        effective_date: str | None = None,
        is_authoritative: bool | None = None,
        doc_code: str | None = None,
    ) -> UploadResult:
        safe_name, file_type = validate_upload(filename, data, self._max_upload_size_bytes)
        content_hash = sha256_bytes(data)

        existing = self._meta.find_document_by_hash(content_hash)
        if existing is not None:
            raise DuplicateDocumentError(
                f"Identical document already exists as '{existing.name}' "
                f"(id={existing.document_id}). Use replace or re-index instead.",
                details={"existing_document_id": existing.document_id},
            )

        now = datetime.now(timezone.utc)
        document_id = new_id()
        version_id = new_id()
        stored_path = self._files.save_original(document_id, version_id, safe_name, data)

        (
            resolved_category,
            resolved_version,
            resolved_date,
            resolved_auth,
            resolved_code,
        ) = self._infer_metadata(
            file_path=stored_path,
            filename=safe_name,
            category=category,
            version_label=version_label,
            effective_date=effective_date,
            is_authoritative=is_authoritative,
            doc_code=doc_code,
        )

        doc = DocumentRecord(
            document_id=document_id,
            name=safe_name,
            category=resolved_category,
            doc_code=resolved_code,
            current_version_id=version_id,
            current_version_label=resolved_version,
            effective_date=resolved_date,
            is_authoritative=resolved_auth,
            status=DocumentStatus.PROCESSING,
            chunk_count=0,
            file_type=file_type,
            file_size_bytes=len(data),
            content_hash=content_hash,
            page_count=None,
            last_error=None,
            created_at=now,
            updated_at=now,
        )
        version = DocumentVersion(
            version_id=version_id,
            document_id=document_id,
            version_label=resolved_version,
            filename=safe_name,
            stored_path=str(stored_path),
            content_hash=content_hash,
            file_type=file_type,
            file_size_bytes=len(data),
            page_count=None,
            effective_date=resolved_date,
            is_authoritative=resolved_auth,
            status=DocumentStatus.PROCESSING,
            is_active=True,
            chunk_count=0,
            uploaded_at=now,
        )
        self._meta.upsert_document(doc)
        self._meta.save_version(version)

        try:
            outcome = self._ingestion.index_version(
                file_path=stored_path,
                filename=safe_name,
                document_id=document_id,
                version_id=version_id,
                category=resolved_category,
                doc_code=resolved_code,
                version_label=resolved_version,
                effective_date=resolved_date,
                is_authoritative=resolved_auth,
                content_hash=content_hash,
                metadata_from_header=(is_authoritative is None and resolved_auth is not None),
            )
        except Exception as exc:
            doc.status = DocumentStatus.FAILED
            doc.last_error = str(exc)
            doc.updated_at = datetime.now(timezone.utc)
            version.status = DocumentStatus.FAILED
            version.last_error = str(exc)
            self._meta.upsert_document(doc)
            self._meta.save_version(version)
            self._meta.log_activity(
                ActivityEvent(
                    event_id=new_id(),
                    event_type="upload_failed",
                    document_id=document_id,
                    document_name=safe_name,
                    message=f"Indexing failed for '{safe_name}': {exc}",
                    created_at=datetime.now(timezone.utc),
                )
            )
            raise

        doc.status = DocumentStatus.INDEXED
        doc.chunk_count = len(outcome.chunks)
        doc.page_count = outcome.parsed.page_count
        doc.updated_at = datetime.now(timezone.utc)
        version.status = DocumentStatus.INDEXED
        version.chunk_count = len(outcome.chunks)
        version.page_count = outcome.parsed.page_count
        self._meta.upsert_document(doc)
        self._meta.save_version(version)
        self._meta.log_activity(
            ActivityEvent(
                event_id=new_id(),
                event_type="uploaded",
                document_id=document_id,
                document_name=safe_name,
                message=(
                    f"Uploaded and indexed '{safe_name}' (v{resolved_version}, "
                    f"{len(outcome.chunks)} chunks)."
                ),
                created_at=datetime.now(timezone.utc),
            )
        )
        return UploadResult(
            document=doc,
            version=version,
            conflicts=outcome.conflicts,
            pricing_facts=outcome.pricing_facts,
        )

    def replace_document(
        self,
        document_id: str,
        *,
        filename: str,
        data: bytes,
        category: str | None = None,
        version_label: str | None = None,
        effective_date: str | None = None,
        is_authoritative: bool | None = None,
        doc_code: str | None = None,
    ) -> UploadResult:
        doc = self._meta.get_document(document_id)
        if doc is None:
            raise DocumentNotFoundError(f"Document '{document_id}' was not found.")

        safe_name, file_type = validate_upload(filename, data, self._max_upload_size_bytes)
        content_hash = sha256_bytes(data)
        previous_version_id = doc.current_version_id
        new_version_id = new_id()
        now = datetime.now(timezone.utc)

        stored_path = self._files.save_original(document_id, new_version_id, safe_name, data)
        (
            resolved_category,
            resolved_version,
            resolved_date,
            resolved_auth,
            resolved_code,
        ) = self._infer_metadata(
            file_path=stored_path,
            filename=safe_name,
            category=category or doc.category,
            version_label=version_label,
            effective_date=effective_date,
            is_authoritative=is_authoritative,
            doc_code=doc_code or doc.doc_code,
        )

        # Save new version record as processing without touching the active old version yet.
        new_version = DocumentVersion(
            version_id=new_version_id,
            document_id=document_id,
            version_label=resolved_version,
            filename=safe_name,
            stored_path=str(stored_path),
            content_hash=content_hash,
            file_type=file_type,
            file_size_bytes=len(data),
            page_count=None,
            effective_date=resolved_date,
            is_authoritative=resolved_auth,
            status=DocumentStatus.PROCESSING,
            is_active=False,
            chunk_count=0,
            uploaded_at=now,
        )
        self._meta.save_version(new_version)

        try:
            outcome = self._ingestion.index_version(
                file_path=stored_path,
                filename=safe_name,
                document_id=document_id,
                version_id=new_version_id,
                category=resolved_category,
                doc_code=resolved_code,
                version_label=resolved_version,
                effective_date=resolved_date,
                is_authoritative=resolved_auth,
                previous_version_id=previous_version_id,
                content_hash=content_hash,
                metadata_from_header=(is_authoritative is None and resolved_auth is not None),
            )
        except Exception as exc:
            new_version.status = DocumentStatus.FAILED
            new_version.last_error = str(exc)
            self._meta.save_version(new_version)
            self._meta.log_activity(
                ActivityEvent(
                    event_id=new_id(),
                    event_type="replace_failed",
                    document_id=document_id,
                    document_name=safe_name,
                    message=f"Replacement failed for '{doc.name}'; previous version preserved: {exc}",
                    created_at=datetime.now(timezone.utc),
                )
            )
            raise

        # Mark old version superseded only AFTER new vectors are persisted safely.
        self._meta.mark_other_versions_inactive(document_id, new_version_id)
        new_version.status = DocumentStatus.INDEXED
        new_version.is_active = True
        new_version.chunk_count = len(outcome.chunks)
        new_version.page_count = outcome.parsed.page_count
        self._meta.save_version(new_version)

        doc.name = safe_name
        doc.category = resolved_category
        doc.doc_code = resolved_code
        doc.current_version_id = new_version_id
        doc.current_version_label = resolved_version
        doc.effective_date = resolved_date
        doc.is_authoritative = resolved_auth
        doc.status = DocumentStatus.INDEXED
        doc.chunk_count = len(outcome.chunks)
        doc.file_type = file_type
        doc.file_size_bytes = len(data)
        doc.content_hash = content_hash
        doc.page_count = outcome.parsed.page_count
        doc.last_error = None
        doc.updated_at = datetime.now(timezone.utc)
        self._meta.upsert_document(doc)

        self._meta.log_activity(
            ActivityEvent(
                event_id=new_id(),
                event_type="replaced",
                document_id=document_id,
                document_name=safe_name,
                message=(
                    f"Replaced document with '{safe_name}' (v{resolved_version}, "
                    f"{len(outcome.chunks)} chunks; previous chunks removed, history retained)."
                ),
                created_at=datetime.now(timezone.utc),
            )
        )
        return UploadResult(
            document=doc,
            version=new_version,
            conflicts=outcome.conflicts,
            pricing_facts=outcome.pricing_facts,
        )

    def reindex_document(self, document_id: str) -> UploadResult:
        doc = self._meta.get_document(document_id)
        if doc is None or doc.current_version_id is None:
            raise DocumentNotFoundError(f"Document '{document_id}' was not found.")
        version = self._meta.get_version(doc.current_version_id)
        if version is None or not self._files.exists(version.stored_path):
            raise DocumentProcessingError(
                f"Preserved source file for '{doc.name}' could not be located on disk."
            )

        outcome = self._ingestion.index_version(
            file_path=Path(version.stored_path),
            filename=version.filename,
            document_id=doc.document_id,
            version_id=version.version_id,
            category=doc.category,
            doc_code=doc.doc_code,
            version_label=version.version_label,
            effective_date=version.effective_date,
            is_authoritative=version.is_authoritative,
            reindexing_same_version=True,
            content_hash=version.content_hash,
        )

        doc.status = DocumentStatus.INDEXED
        doc.chunk_count = len(outcome.chunks)
        doc.page_count = outcome.parsed.page_count
        doc.last_error = None
        doc.updated_at = datetime.now(timezone.utc)
        version.status = DocumentStatus.INDEXED
        version.chunk_count = len(outcome.chunks)
        version.page_count = outcome.parsed.page_count
        version.last_error = None
        self._meta.upsert_document(doc)
        self._meta.save_version(version)

        self._meta.log_activity(
            ActivityEvent(
                event_id=new_id(),
                event_type="reindexed",
                document_id=doc.document_id,
                document_name=doc.name,
                message=f"Re-indexed '{doc.name}' (v{doc.current_version_label}, {len(outcome.chunks)} chunks).",
                created_at=datetime.now(timezone.utc),
            )
        )
        return UploadResult(
            document=doc,
            version=version,
            conflicts=outcome.conflicts,
            pricing_facts=outcome.pricing_facts,
        )

    def list_documents(self) -> list[DocumentRecord]:
        return self._meta.list_documents()

    def get_document_detail(
        self, document_id: str
    ) -> tuple[DocumentRecord, list[DocumentVersion], list[PricingFact]]:
        doc = self._meta.get_document(document_id)
        if doc is None:
            raise DocumentNotFoundError(f"Document '{document_id}' was not found.")
        versions = self._meta.list_versions(document_id)
        facts: list[PricingFact] = []
        for v in versions:
            facts.extend(self._meta.list_pricing_facts_for_version(v.version_id))
        return doc, versions, facts

    def delete_document(self, document_id: str) -> DocumentRecord:
        doc = self._meta.get_document(document_id)
        if doc is None:
            raise DocumentNotFoundError(f"Document '{document_id}' was not found.")
        self._vectors.delete_by_document(document_id)
        self._files.delete_document_files(document_id)
        self._meta.delete_document(document_id)
        self._meta.log_activity(
            ActivityEvent(
                event_id=new_id(),
                event_type="deleted",
                document_id=document_id,
                document_name=doc.name,
                message=f"Deleted '{doc.name}' and removed all indexed vectors and files.",
                created_at=datetime.now(timezone.utc),
            )
        )
        return doc
