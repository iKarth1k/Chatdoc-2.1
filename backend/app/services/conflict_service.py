"""Conflict management service coordinating deterministic detection and lookup."""

from __future__ import annotations

import logging
from datetime import datetime, timezone

from backend.app.core.exceptions import ConflictNotFoundError
from backend.app.domain.conflict_resolver import detect_conflicts_for_new_facts
from backend.app.domain.models import ActivityEvent, ConflictRecord, PricingFact
from backend.app.domain.ports import MetadataStore
from backend.app.utils.hashing import new_id
from backend.app.utils.text import content_tokens

logger = logging.getLogger(__name__)

_PRICING_QUERY_TERMS: frozenset[str] = frozenset(
    {
        "price", "pricing", "cost", "fee", "fees", "rate", "rates", "charge",
        "charges", "monthly", "package", "plan", "inr", "rs", "rupees",
        "enterprise", "growth", "starter", "setup", "revision", "billing",
    }
)


class ConflictService:
    """Detects, persists, and surfaces pricing conflicts across document versions."""

    def __init__(self, metadata_store: MetadataStore) -> None:
        self._meta = metadata_store

    def evaluate_new_facts(self, new_facts: list[PricingFact]) -> list[ConflictRecord]:
        if not new_facts:
            return []
        existing = self._meta.list_all_pricing_facts()
        detected = detect_conflicts_for_new_facts(new_facts, existing)
        for conflict in detected:
            self._meta.save_conflict(conflict)
            self._meta.log_activity(
                ActivityEvent(
                    event_id=new_id(),
                    event_type="conflict_detected",
                    document_id=conflict.new_document_id,
                    document_name=conflict.new_document_name,
                    message=(
                        f"Conflict on {conflict.item_label}: "
                        f"{conflict.previous_amount:,.0f} ({conflict.previous_document_name}) vs "
                        f"{conflict.new_amount:,.0f} ({conflict.new_document_name}) "
                        f"[{conflict.status.value}]."
                    ),
                    created_at=datetime.now(timezone.utc),
                )
            )
            logger.info(
                "Recorded pricing conflict '%s' for %s (%s vs %s -> %s).",
                conflict.conflict_id,
                conflict.item_key,
                conflict.previous_amount,
                conflict.new_amount,
                conflict.status.value,
            )
        return detected

    def list_conflicts(self) -> list[ConflictRecord]:
        return self._meta.list_conflicts()

    def get_conflict(self, conflict_id: str) -> ConflictRecord:
        conflict = self._meta.get_conflict(conflict_id)
        if conflict is None:
            raise ConflictNotFoundError(f"Conflict '{conflict_id}' was not found.")
        return conflict

    def find_relevant_conflicts(
        self,
        query: str,
        doc_ids: set[str],
        *,
        allowed_document_ids: set[str] | None = None,
    ) -> list[ConflictRecord]:
        """Return conflicts relevant to a pricing-related user question.

        When `allowed_document_ids` is provided, only conflicts whose source
        documents are BOTH authorized are returned (fail-closed authorization).
        """
        if allowed_document_ids is not None and not allowed_document_ids:
            return []

        query_terms = content_tokens(query)
        if not (query_terms & _PRICING_QUERY_TERMS):
            return []

        all_conflicts = self._meta.list_conflicts()
        exact_item_matches: list[ConflictRecord] = []
        doc_level_matches: list[ConflictRecord] = []
        for c in all_conflicts:
            if allowed_document_ids is not None and (
                c.previous_document_id not in allowed_document_ids
                or c.new_document_id not in allowed_document_ids
            ):
                continue
            item_terms = content_tokens(f"{c.item_label} {c.item_key.replace('_', ' ')}") - {
                "package",
                "plan",
                "fee",
                "fees",
                "one",
                "time",
            }
            touches_docs = (c.previous_document_id in doc_ids) or (c.new_document_id in doc_ids)
            if query_terms & item_terms:
                exact_item_matches.append(c)
            elif touches_docs:
                doc_level_matches.append(c)
        # Prefer item-specific conflicts so asking about "Enterprise" doesn't pull in unrelated items.
        return exact_item_matches if exact_item_matches else doc_level_matches
