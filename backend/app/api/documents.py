"""Document upload, replacement, re-indexing, inspection, and deletion endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends, File, Form, UploadFile, status

from backend.app.api.dependencies import get_document_service
from backend.app.domain.models import DocumentRecord, DocumentVersion
from backend.app.schemas.documents import (
    ConflictBriefDTO,
    DocumentActionResponse,
    DocumentDetailDTO,
    DocumentListResponse,
    DocumentSummaryDTO,
    DocumentVersionDTO,
    PricingFactDTO,
)
from backend.app.services.document_service import DocumentService, UploadResult

router = APIRouter(prefix="/documents", tags=["documents"])


def _doc_to_dto(doc: DocumentRecord) -> DocumentSummaryDTO:
    return DocumentSummaryDTO(
        document_id=doc.document_id,
        name=doc.name,
        category=doc.category,
        doc_code=doc.doc_code,
        current_version_id=doc.current_version_id,
        current_version_label=doc.current_version_label,
        effective_date=doc.effective_date,
        is_authoritative=doc.is_authoritative,
        status=doc.status.value,
        chunk_count=doc.chunk_count,
        file_type=doc.file_type,
        file_size_bytes=doc.file_size_bytes,
        page_count=doc.page_count,
        last_error=doc.last_error,
        created_at=doc.created_at,
        updated_at=doc.updated_at,
    )


def _ver_to_dto(ver: DocumentVersion) -> DocumentVersionDTO:
    return DocumentVersionDTO(
        version_id=ver.version_id,
        document_id=ver.document_id,
        version_label=ver.version_label,
        filename=ver.filename,
        file_type=ver.file_type,
        file_size_bytes=ver.file_size_bytes,
        page_count=ver.page_count,
        effective_date=ver.effective_date,
        is_authoritative=ver.is_authoritative,
        status=ver.status.value,
        is_active=ver.is_active,
        chunk_count=ver.chunk_count,
        uploaded_at=ver.uploaded_at,
        last_error=ver.last_error,
    )


def _action_response(result: UploadResult, message: str) -> DocumentActionResponse:
    return DocumentActionResponse(
        document=_doc_to_dto(result.document),
        version=_ver_to_dto(result.version),
        pricing_facts_extracted=len(result.pricing_facts),
        conflicts_detected=[
            ConflictBriefDTO(
                conflict_id=c.conflict_id,
                item_label=c.item_label,
                currency=c.currency,
                previous_amount=c.previous_amount,
                new_amount=c.new_amount,
                billing_cycle=c.billing_cycle,
                status=c.status.value,
                authoritative_document_name=c.authoritative_document_name,
                authoritative_amount=c.authoritative_amount,
                resolution_reason=c.resolution_reason,
            )
            for c in result.conflicts
        ],
        message=message,
    )


def _parse_optional_bool(raw: str | None) -> bool | None:
    if raw is None or not raw.strip():
        return None
    val = raw.strip().lower()
    if val in ("true", "1", "yes"):
        return True
    if val in ("false", "0", "no"):
        return False
    return None


@router.post("/upload", response_model=DocumentActionResponse, status_code=status.HTTP_201_CREATED)
async def upload_document(
    file: UploadFile = File(...),
    category: str | None = Form(default=None),
    version_label: str | None = Form(default=None),
    effective_date: str | None = Form(default=None),
    is_authoritative: str | None = Form(default=None),
    doc_code: str | None = Form(default=None),
    service: DocumentService = Depends(get_document_service),
) -> DocumentActionResponse:
    data = await file.read()
    result = service.upload_document(
        filename=file.filename or "document",
        data=data,
        category=category,
        version_label=version_label,
        effective_date=effective_date,
        is_authoritative=_parse_optional_bool(is_authoritative),
        doc_code=doc_code,
    )
    msg = (
        f"Uploaded '{result.document.name}' (v{result.version.version_label}) "
        f"with {result.version.chunk_count} chunks."
    )
    if result.conflicts:
        msg += f" Detected {len(result.conflicts)} pricing conflict(s)."
    return _action_response(result, msg)


@router.post("/{document_id}/replace", response_model=DocumentActionResponse)
async def replace_document(
    document_id: str,
    file: UploadFile = File(...),
    category: str | None = Form(default=None),
    version_label: str | None = Form(default=None),
    effective_date: str | None = Form(default=None),
    is_authoritative: str | None = Form(default=None),
    doc_code: str | None = Form(default=None),
    service: DocumentService = Depends(get_document_service),
) -> DocumentActionResponse:
    data = await file.read()
    result = service.replace_document(
        document_id,
        filename=file.filename or "document",
        data=data,
        category=category,
        version_label=version_label,
        effective_date=effective_date,
        is_authoritative=_parse_optional_bool(is_authoritative),
        doc_code=doc_code,
    )
    msg = (
        f"Replaced document with '{result.document.name}' "
        f"(v{result.version.version_label}, {result.version.chunk_count} chunks)."
    )
    if result.conflicts:
        msg += f" Detected {len(result.conflicts)} pricing conflict(s)."
    return _action_response(result, msg)


@router.post("/{document_id}/reindex", response_model=DocumentActionResponse)
def reindex_document(
    document_id: str,
    service: DocumentService = Depends(get_document_service),
) -> DocumentActionResponse:
    result = service.reindex_document(document_id)
    return _action_response(
        result,
        f"Re-indexed '{result.document.name}' ({result.version.chunk_count} chunks).",
    )


@router.get("", response_model=DocumentListResponse)
def list_documents(
    service: DocumentService = Depends(get_document_service),
) -> DocumentListResponse:
    docs = service.list_documents()
    return DocumentListResponse(documents=[_doc_to_dto(d) for d in docs], total=len(docs))


@router.get("/{document_id}", response_model=DocumentDetailDTO)
def get_document(
    document_id: str,
    service: DocumentService = Depends(get_document_service),
) -> DocumentDetailDTO:
    doc, versions, facts = service.get_document_detail(document_id)
    summary = _doc_to_dto(doc)
    return DocumentDetailDTO(
        **summary.model_dump(),
        versions=[_ver_to_dto(v) for v in versions],
        pricing_facts=[
            PricingFactDTO(
                fact_id=f.fact_id,
                version_id=f.version_id,
                version_label=f.version_label,
                effective_date=f.effective_date,
                is_authoritative=f.is_authoritative,
                item_key=f.item_key,
                item_label=f.item_label,
                currency=f.currency,
                amount=f.amount,
                billing_cycle=f.billing_cycle,
                section=f.section,
                page_number=f.page_number,
                raw_passage=f.raw_passage,
            )
            for f in facts
        ],
    )


@router.delete("/{document_id}")
def delete_document(
    document_id: str,
    service: DocumentService = Depends(get_document_service),
) -> dict[str, str]:
    deleted = service.delete_document(document_id)
    return {"status": "deleted", "document_id": deleted.document_id, "name": deleted.name}
