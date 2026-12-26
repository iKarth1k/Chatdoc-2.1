"""Unit tests for pure domain rules and validation utilities (no ML/IO required)."""

from __future__ import annotations

from datetime import datetime, timezone

import pytest

from backend.app.core.exceptions import (
    FileTooLargeError,
    InvalidInputError,
    UnsupportedFileTypeError,
)
from backend.app.domain.conflict_resolver import (
    detect_conflicts_for_new_facts,
    resolve_authority,
)
from backend.app.domain.evidence_gate import evaluate_evidence
from backend.app.domain.models import (
    ConflictStatus,
    DocumentChunk,
    PricingFact,
    RetrievedChunk,
)
from backend.app.domain.pricing_extractor import extract_pricing_facts
from backend.app.utils.validation import (
    extract_header_metadata,
    parse_version_tuple,
    sanitize_filename,
    validate_upload,
)


def _make_fact(
    *,
    version_id: str,
    doc_name: str,
    amount: float,
    version_label: str = "1.0",
    effective_date: str | None = "2025-01-01",
    is_authoritative: bool | None = True,
    item_key: str = "enterprise_package",
    item_label: str = "Enterprise Package",
    billing_cycle: str = "monthly",
) -> PricingFact:
    return PricingFact(
        fact_id=f"f-{version_id}-{item_key}",
        document_id=f"d-{version_id}",
        version_id=version_id,
        document_name=doc_name,
        doc_code="PRC-001",
        category="pricing",
        version_label=version_label,
        effective_date=effective_date,
        is_authoritative=is_authoritative,
        item_key=item_key,
        item_label=item_label,
        currency="INR",
        amount=amount,
        billing_cycle=billing_cycle,
        section="Pricing",
        page_number=1,
        raw_passage=f"{item_label} = INR {amount:,.0f} per month",
        extracted_at=datetime.now(timezone.utc),
    )


class TestValidation:
    def test_sanitize_strips_traversal(self) -> None:
        assert sanitize_filename("../../secret docs/Pricing v2!.pdf") == "Pricing_v2.pdf"

    def test_rejects_disguised_pdf(self) -> None:
        with pytest.raises(UnsupportedFileTypeError):
            validate_upload("fake.pdf", b"not really a pdf", 1024 * 1024)

    def test_rejects_empty_and_oversized(self) -> None:
        with pytest.raises(InvalidInputError):
            validate_upload("notes.md", b"", 1024)
        with pytest.raises(FileTooLargeError):
            validate_upload("notes.md", b"a" * 2048, 1024)

    def test_extracts_header_metadata(self) -> None:
        text = "Document ID: PRC-001\nVersion: 2.0\nEffective Date: 2026-04-01\nAuthoritative: true"
        meta = extract_header_metadata(text)
        assert meta["document_id"] == "PRC-001"
        assert meta["version"] == "2.0"
        assert meta["effective_date"] == "2026-04-01"
        assert meta["authoritative"] == "true"

    def test_parse_version_tuple(self) -> None:
        assert parse_version_tuple("v2.1") == (2, 1, 0)
        assert parse_version_tuple("1") == (1, 0, 0)
        assert parse_version_tuple("draft") is None


class TestEvidenceGate:
    def _chunk(self, text: str, score: float) -> RetrievedChunk:
        return RetrievedChunk(
            chunk_id="c1",
            document_id="d1",
            version_id="v1",
            document_name="brandstory_pricing_v1.pdf",
            category="pricing",
            version_label="1.0",
            effective_date="2025-01-01",
            section="Enterprise Package",
            page_number=2,
            text=text,
            score=score,
        )

    def test_supports_grounded_match(self) -> None:
        decision = evaluate_evidence(
            "What is the monthly price of the Enterprise package?",
            [self._chunk("Enterprise package = INR 50,000 per month.", score=0.72)],
            min_score=0.35,
            min_lexical_overlap=0.20,
            min_keyword_matches=1,
        )
        assert decision.supported is True
        assert len(decision.selected_chunks) == 1

    def test_refuses_low_similarity(self) -> None:
        decision = evaluate_evidence(
            "What is the capital of France?",
            [self._chunk("Enterprise package = INR 50,000 per month.", score=0.22)],
            min_score=0.35,
            min_lexical_overlap=0.20,
            min_keyword_matches=1,
        )
        assert decision.supported is False

    def test_refuses_high_similarity_without_lexical_grounding(self) -> None:
        # Proves similarity score alone is NOT treated as proof of support.
        decision = evaluate_evidence(
            "Does BrandStory provide Kubernetes SRE migration?",
            [self._chunk("Starter package includes SEO checklist and monthly PDF report.", score=0.55)],
            min_score=0.45,
            min_lexical_overlap=0.35,
            min_keyword_matches=2,
        )
        assert decision.supported is False

    def test_refuses_brand_name_only_overlap(self) -> None:
        # Ubiquitous brand words must not trick the evidence gate on off-topic questions.
        decision = evaluate_evidence(
            "Does BrandStory Digital offer blockchain mining hardware in Antarctica?",
            [self._chunk("BrandStory Digital offers SEO and paid media acquisition.", score=0.48)],
            min_score=0.45,
            min_lexical_overlap=0.35,
            min_keyword_matches=2,
        )
        assert decision.supported is False
        assert decision.keyword_matches == 0


class TestPricingExtractor:
    def test_extracts_prose_table_and_skips_historical_phrase(self) -> None:
        chunk = DocumentChunk(
            chunk_id="c1",
            document_id="d2",
            version_id="v2",
            document_name="brandstory_pricing_v2.pdf",
            category="pricing",
            version_label="2.0",
            effective_date="2026-04-01",
            is_authoritative=True,
            chunk_index=0,
            section="Updated Pricing",
            page_number=1,
            text=(
                "Enterprise Package | INR 65,000 | Monthly | Increased from INR 50,000\n"
                "Growth package = ₹40,000 per month.\n"
                "One-Time Setup Fee = Rs. 20,000."
            ),
        )
        facts = extract_pricing_facts([chunk], doc_code="PRC-001")
        by_key = {f.item_key: f for f in facts}
        assert by_key["enterprise_package"].amount == 65000.0
        assert by_key["enterprise_package"].billing_cycle == "monthly"
        assert by_key["growth_package"].amount == 40000.0
        assert by_key["setup_fee"].amount == 20000.0
        assert by_key["setup_fee"].billing_cycle == "one_time"


class TestConflictResolver:
    def test_explicit_authority_flag_wins_over_newer_date(self) -> None:
        auth = _make_fact(
            version_id="v1", doc_name="Pricing_Official.pdf", amount=50000,
            effective_date="2025-01-01", is_authoritative=True,
        )
        draft = _make_fact(
            version_id="v2", doc_name="Pricing_Draft.pdf", amount=70000,
            effective_date="2026-06-01", is_authoritative=False,
        )
        status, winner, _ = resolve_authority(auth, draft)
        assert status == ConflictStatus.RESOLVED
        assert winner is auth

    def test_later_effective_date_wins_when_both_authoritative(self) -> None:
        v1 = _make_fact(version_id="v1", doc_name="Pricing_v1.pdf", amount=50000, version_label="1.0", effective_date="2025-01-01")
        v2 = _make_fact(version_id="v2", doc_name="Pricing_v2.pdf", amount=65000, version_label="2.0", effective_date="2026-04-01")
        conflicts = detect_conflicts_for_new_facts([v2], [v1])
        assert len(conflicts) == 1
        assert conflicts[0].status == ConflictStatus.RESOLVED
        assert conflicts[0].previous_amount == 50000.0
        assert conflicts[0].new_amount == 65000.0
        assert conflicts[0].authoritative_amount == 65000.0
        assert conflicts[0].authoritative_document_name == "Pricing_v2.pdf"

    def test_missing_metadata_flags_human_review(self) -> None:
        a = _make_fact(version_id="v1", doc_name="Pricing_A.pdf", amount=50000, version_label="custom", effective_date=None, is_authoritative=None)
        b = _make_fact(version_id="v2", doc_name="Pricing_B.pdf", amount=65000, version_label="final", effective_date=None, is_authoritative=None)
        status, winner, reason = resolve_authority(a, b)
        assert status == ConflictStatus.NEEDS_REVIEW
        assert winner is None
        assert "human review" in reason.lower()
