"""Multi-signal evidence gate enforcing grounded refusal before LLM generation.

Similarity score alone is unreliable with small dense models (e.g., an off-topic
question can still return cosine ~0.38). We combine:
1. Minimum dense cosine similarity score on the top chunk.
2. Lexical overlap between query content tokens and retrieved passage tokens.
3. Minimum absolute number of matched query content keywords.
"""

from __future__ import annotations

from backend.app.domain.models import EvidenceDecision, RetrievedChunk
from backend.app.utils.text import content_tokens

# Generic brand/request terms that appear across most chunks and cannot prove
# topical evidence on their own (e.g., "Does BrandStory Digital offer X?").
_LOW_SIGNAL_EVIDENCE_TERMS: frozenset[str] = frozenset(
    {
        "brandstory",
        "digital",
        "company",
        "agency",
        "team",
        "client",
        "clients",
        "offer",
        "offers",
        "offered",
        "provide",
        "provides",
        "provided",
        "available",
        "include",
        "includes",
        "included",
        "support",
    }
)


def evaluate_evidence(
    query: str,
    retrieved: list[RetrievedChunk],
    *,
    min_score: float,
    min_lexical_overlap: float,
    min_keyword_matches: int,
) -> EvidenceDecision:
    """Return a fail-closed EvidenceDecision indicating whether generation is safe."""
    if not retrieved:
        return EvidenceDecision(
            supported=False,
            top_score=0.0,
            lexical_overlap=0.0,
            keyword_matches=0,
            reason="No document chunks were retrieved.",
        )

    top_score = max(chunk.score for chunk in retrieved)
    if top_score < min_score:
        return EvidenceDecision(
            supported=False,
            top_score=round(top_score, 4),
            lexical_overlap=0.0,
            keyword_matches=0,
            reason=(
                f"Top retrieval similarity ({top_score:.3f}) is below threshold "
                f"({min_score:.3f})."
            ),
        )

    # Keep chunks reasonably close to the best hit so weak noise does not enter the prompt.
    score_floor = max(min_score * 0.8, top_score - 0.25)
    relevant = [chunk for chunk in retrieved if chunk.score >= score_floor]

    raw_query_terms = content_tokens(query)
    # Strip ubiquitous brand/meta words when topic-specific terms exist.
    specific_terms = raw_query_terms - _LOW_SIGNAL_EVIDENCE_TERMS
    query_terms = specific_terms if specific_terms else raw_query_terms
    if not query_terms:
        # Very short/stopword-only queries cannot establish factual grounding.
        return EvidenceDecision(
            supported=False,
            top_score=round(top_score, 4),
            lexical_overlap=0.0,
            keyword_matches=0,
            reason="Query does not contain enough specific terms to verify evidence.",
        )

    context_terms: set[str] = set()
    for chunk in relevant:
        context_terms.update(content_tokens(f"{chunk.document_name} {chunk.section} {chunk.text}"))

    matched = query_terms & context_terms
    overlap = len(matched) / len(query_terms)
    match_count = len(matched)

    if match_count < min_keyword_matches or overlap < min_lexical_overlap:
        return EvidenceDecision(
            supported=False,
            top_score=round(top_score, 4),
            lexical_overlap=round(overlap, 4),
            keyword_matches=match_count,
            reason=(
                f"Insufficient lexical grounding (matched {match_count}/{len(query_terms)} "
                f"content terms, overlap={overlap:.2f} < {min_lexical_overlap:.2f})."
            ),
        )

    return EvidenceDecision(
        supported=True,
        top_score=round(top_score, 4),
        lexical_overlap=round(overlap, 4),
        keyword_matches=match_count,
        reason="Retrieved passages meet both semantic similarity and lexical evidence thresholds.",
        selected_chunks=relevant,
    )
