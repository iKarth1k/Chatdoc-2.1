"""Deterministic authority resolution for conflicting pricing facts.

Precedence rules (NEVER uses upload timestamp as proof of authority):
1. Explicit `is_authoritative` flag when one fact is True and the other is False.
2. Explicit `effective_date` (later ISO date wins).
3. Parsed semantic `version_label` (e.g., 2.0 > 1.0).
4. Otherwise mark `needs_review` and flag for human review.
"""

from __future__ import annotations

from datetime import datetime, timezone

from backend.app.domain.models import (
    ConflictRecord,
    ConflictStatus,
    PricingFact,
    effective_date_value,
)
from backend.app.utils.hashing import new_id
from backend.app.utils.validation import parse_version_tuple


def resolve_authority(
    fact_a: PricingFact,
    fact_b: PricingFact,
) -> tuple[ConflictStatus, PricingFact | None, str]:
    """Determine which PricingFact is authoritative, or flag for human review."""
    # Rule 1: Explicit authority flag disagreement.
    if fact_a.is_authoritative is True and fact_b.is_authoritative is False:
        return (
            ConflictStatus.RESOLVED,
            fact_a,
            f"'{fact_a.document_name}' (v{fact_a.version_label}) is explicitly marked authoritative, "
            f"while '{fact_b.document_name}' (v{fact_b.version_label}) is marked non-authoritative.",
        )
    if fact_b.is_authoritative is True and fact_a.is_authoritative is False:
        return (
            ConflictStatus.RESOLVED,
            fact_b,
            f"'{fact_b.document_name}' (v{fact_b.version_label}) is explicitly marked authoritative, "
            f"while '{fact_a.document_name}' (v{fact_a.version_label}) is marked non-authoritative.",
        )

    # Rule 2: Compare explicit effective dates.
    date_a = effective_date_value(fact_a.effective_date)
    date_b = effective_date_value(fact_b.effective_date)
    if date_a is not None and date_b is not None and date_a != date_b:
        winner, loser = (fact_a, fact_b) if date_a > date_b else (fact_b, fact_a)
        return (
            ConflictStatus.RESOLVED,
            winner,
            f"'{winner.document_name}' (effective {winner.effective_date}) has a later effective "
            f"date than '{loser.document_name}' (effective {loser.effective_date}).",
        )

    # If both exist and dates match, or one lacks an effective date, compare semantic version only
    # when both carry valid version numbers and authority is not contradicted.
    ver_a = parse_version_tuple(fact_a.version_label)
    ver_b = parse_version_tuple(fact_b.version_label)
    if (
        (date_a is None and date_b is None) or (date_a == date_b)
    ) and ver_a is not None and ver_b is not None and ver_a != ver_b:
        winner, loser = (fact_a, fact_b) if ver_a > ver_b else (fact_b, fact_a)
        return (
            ConflictStatus.RESOLVED,
            winner,
            f"Effective dates are equal or absent; '{winner.document_name}' (v{winner.version_label}) "
            f"supersedes '{loser.document_name}' (v{loser.version_label}) by version number.",
        )

    # Rule 4: Ambiguous metadata — NEVER guess from upload time.
    return (
        ConflictStatus.NEEDS_REVIEW,
        None,
        "Authority could not be established deterministically from explicit metadata "
        "(missing or conflicting authority flags, effective dates, or versions). "
        "Flagged for human review.",
    )


def _chronological_order(fact_a: PricingFact, fact_b: PricingFact) -> tuple[PricingFact, PricingFact]:
    """Order (previous, new) using effective date, then version, then extraction time."""
    date_a = effective_date_value(fact_a.effective_date)
    date_b = effective_date_value(fact_b.effective_date)
    if date_a is not None and date_b is not None and date_a != date_b:
        return (fact_a, fact_b) if date_a < date_b else (fact_b, fact_a)
    ver_a = parse_version_tuple(fact_a.version_label)
    ver_b = parse_version_tuple(fact_b.version_label)
    if ver_a is not None and ver_b is not None and ver_a != ver_b:
        return (fact_a, fact_b) if ver_a < ver_b else (fact_b, fact_a)
    return (fact_a, fact_b) if fact_a.extracted_at <= fact_b.extracted_at else (fact_b, fact_a)


def detect_conflicts_for_new_facts(
    new_facts: list[PricingFact],
    existing_facts: list[PricingFact],
) -> list[ConflictRecord]:
    """Compare newly extracted facts against historical facts to detect price conflicts."""
    conflicts: list[ConflictRecord] = []
    now = datetime.now(timezone.utc)

    # Compare each new fact against the most recent differing fact per other document version.
    seen_pairs: set[tuple[str, str, str]] = set()
    for incoming in new_facts:
        for prior in existing_facts:
            if prior.version_id == incoming.version_id:
                continue
            if prior.item_key != incoming.item_key:
                continue
            if prior.billing_cycle != incoming.billing_cycle:
                continue
            if prior.currency != incoming.currency:
                continue
            if round(prior.amount, 2) == round(incoming.amount, 2):
                continue

            prev_fact, curr_fact = _chronological_order(prior, incoming)
            pair_key = (incoming.item_key, prev_fact.version_id, curr_fact.version_id)
            if pair_key in seen_pairs:
                continue
            seen_pairs.add(pair_key)

            status, winner, reason = resolve_authority(prev_fact, curr_fact)
            conflicts.append(
                ConflictRecord(
                    conflict_id=new_id(),
                    item_key=incoming.item_key,
                    item_label=incoming.item_label,
                    currency=incoming.currency,
                    previous_amount=prev_fact.amount,
                    new_amount=curr_fact.amount,
                    billing_cycle=incoming.billing_cycle,
                    previous_document_id=prev_fact.document_id,
                    previous_version_id=prev_fact.version_id,
                    previous_document_name=prev_fact.document_name,
                    previous_version_label=prev_fact.version_label,
                    previous_effective_date=prev_fact.effective_date,
                    previous_passage=prev_fact.raw_passage,
                    new_document_id=curr_fact.document_id,
                    new_version_id=curr_fact.version_id,
                    new_document_name=curr_fact.document_name,
                    new_version_label=curr_fact.version_label,
                    new_effective_date=curr_fact.effective_date,
                    new_passage=curr_fact.raw_passage,
                    status=status,
                    authoritative_version_id=winner.version_id if winner else None,
                    authoritative_document_name=winner.document_name if winner else None,
                    authoritative_amount=winner.amount if winner else None,
                    resolution_reason=reason,
                    detected_at=now,
                )
            )
    return conflicts
