"""Pricing conflict monitor endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from backend.app.api.dependencies import get_conflict_service
from backend.app.domain.models import ConflictRecord, ConflictStatus
from backend.app.schemas.conflicts import ConflictDTO, ConflictListResponse
from backend.app.services.conflict_service import ConflictService

router = APIRouter(prefix="/conflicts", tags=["conflicts"])


def conflict_to_dto(c: ConflictRecord) -> ConflictDTO:
    return ConflictDTO(
        conflict_id=c.conflict_id,
        item_key=c.item_key,
        item_label=c.item_label,
        currency=c.currency,
        previous_amount=c.previous_amount,
        new_amount=c.new_amount,
        billing_cycle=c.billing_cycle,
        previous_document_id=c.previous_document_id,
        previous_version_id=c.previous_version_id,
        previous_document_name=c.previous_document_name,
        previous_version_label=c.previous_version_label,
        previous_effective_date=c.previous_effective_date,
        previous_passage=c.previous_passage,
        new_document_id=c.new_document_id,
        new_version_id=c.new_version_id,
        new_document_name=c.new_document_name,
        new_version_label=c.new_version_label,
        new_effective_date=c.new_effective_date,
        new_passage=c.new_passage,
        status=c.status.value,
        authoritative_version_id=c.authoritative_version_id,
        authoritative_document_name=c.authoritative_document_name,
        authoritative_amount=c.authoritative_amount,
        resolution_reason=c.resolution_reason,
        detected_at=c.detected_at,
    )


@router.get("", response_model=ConflictListResponse)
def list_conflicts(
    service: ConflictService = Depends(get_conflict_service),
) -> ConflictListResponse:
    conflicts = service.list_conflicts()
    resolved = sum(1 for c in conflicts if c.status == ConflictStatus.RESOLVED)
    needs_review = sum(1 for c in conflicts if c.status == ConflictStatus.NEEDS_REVIEW)
    return ConflictListResponse(
        conflicts=[conflict_to_dto(c) for c in conflicts],
        total=len(conflicts),
        resolved_count=resolved,
        needs_review_count=needs_review,
    )


@router.get("/{conflict_id}", response_model=ConflictDTO)
def get_conflict(
    conflict_id: str,
    service: ConflictService = Depends(get_conflict_service),
) -> ConflictDTO:
    return conflict_to_dto(service.get_conflict(conflict_id))
