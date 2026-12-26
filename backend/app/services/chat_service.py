"""RAG chat orchestration service with prompt injection defense, fail-closed grounding, and conflict awareness."""

from __future__ import annotations

import inspect
import logging
import time
from dataclasses import dataclass, replace
from datetime import datetime, timezone

from backend.app.core.logging import request_id_var
from backend.app.core.security_logging import log_security_event
from backend.app.domain.evidence_gate import evaluate_evidence
from backend.app.domain.models import (
    Citation,
    ConflictRecord,
    RetrievalSnapshot,
    RetrievedChunk,
)
from backend.app.domain.ports import Embedder, MetadataStore, TextGenerator, VectorStore
from backend.app.domain.prompt_builder import build_rag_prompts
from backend.app.domain.prompt_security import (
    DetectionCategory,
    PromptSecurityScanner,
    RiskLevel,
    SecurityAction,
)
from backend.app.services.conflict_service import ConflictService
from backend.app.utils.hashing import new_id
from backend.app.utils.text import truncate_text

logger = logging.getLogger(__name__)


@dataclass(slots=True)
class ChatResult:
    request_id: str
    answer: str
    refused: bool
    refusal_reason: str | None
    citations: list[Citation]
    conflicts: list[ConflictRecord]
    retrieved_chunks: list[RetrievedChunk]
    latency_ms: int
    top_score: float
    lexical_overlap: float


class ChatService:
    """Executes input guard -> authorized retrieve -> chunk guard -> evidence gate -> grounded generate -> output guard."""

    def __init__(
        self,
        *,
        embedder: Embedder,
        vector_store: VectorStore,
        metadata_store: MetadataStore,
        llm_generator: TextGenerator,
        conflict_service: ConflictService,
        top_k: int = 5,
        min_score: float = 0.35,
        min_lexical_overlap: float = 0.20,
        min_keyword_matches: int = 1,
        refusal_message: str,
        security_scanner: PromptSecurityScanner | None = None,
    ) -> None:
        self._embedder = embedder
        self._vectors = vector_store
        self._meta = metadata_store
        self._llm = llm_generator
        self._conflicts = conflict_service
        self._top_k = top_k
        self._min_score = min_score
        self._min_lexical_overlap = min_lexical_overlap
        self._min_keyword_matches = min_keyword_matches
        self._refusal_message = refusal_message
        self._security = security_scanner or PromptSecurityScanner()

    def _supports_allowed_doc_filter(self) -> bool:
        try:
            sig = inspect.signature(self._vectors.search)
        except (TypeError, ValueError):
            return False
        return "allowed_document_ids" in sig.parameters or any(
            p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values()
        )

    def _authorized_search(
        self,
        query_vector: list[float],
        *,
        allowed_document_ids: set[str] | None,
    ) -> list[RetrievedChunk]:
        if allowed_document_ids is None:
            return self._vectors.search(query_vector, top_k=self._top_k)

        if not allowed_document_ids:
            # Fail closed on explicit empty allowlist without touching the vector DB.
            return []

        if self._supports_allowed_doc_filter():
            raw_hits = self._vectors.search(
                query_vector,
                top_k=self._top_k,
                allowed_document_ids=allowed_document_ids,
            )
        else:
            raw_hits = self._vectors.search(query_vector, top_k=self._top_k)

        # Defense-in-depth: ALWAYS enforce document allowlist before chunks leave retrieval.
        return [ch for ch in raw_hits if ch.document_id in allowed_document_ids]

    def _fail_closed_refusal(
        self,
        *,
        req_id: str,
        t0: float,
        answer: str,
        reason: str,
        retrieved_chunks: list[RetrievedChunk] | None = None,
        top_score: float = 0.0,
        lexical_overlap: float = 0.0,
    ) -> ChatResult:
        latency_ms = int((time.perf_counter() - t0) * 1000)
        return ChatResult(
            request_id=req_id,
            answer=answer,
            refused=True,
            refusal_reason=reason,
            citations=[],
            conflicts=[],
            retrieved_chunks=retrieved_chunks or [],
            latency_ms=latency_ms,
            top_score=top_score,
            lexical_overlap=lexical_overlap,
        )

    def answer_question(
        self,
        query: str,
        *,
        allowed_document_ids: set[str] | None = None,
        session_id: str | None = None,
    ) -> ChatResult:
        t0 = time.perf_counter()
        req_id = new_id()
        token = request_id_var.set(req_id)
        try:
            clean_query = query.strip()

            # 1. Direct user prompt security inspection (fail closed on unexpected error).
            try:
                user_finding = self._security.inspect_user_prompt(clean_query)
            except Exception:
                log_security_event(
                    detection_category=DetectionCategory.SECURITY_CHECK_ERROR.value,
                    risk_level=RiskLevel.HIGH.value,
                    outcome="error",
                    action_taken=SecurityAction.FAIL_CLOSED_REFUSE.value,
                    request_id=req_id,
                    session_id=session_id,
                    source="chat_user_prompt",
                )
                return self._fail_closed_refusal(
                    req_id=req_id,
                    t0=t0,
                    answer=self._security.policy.user_refusal_message,
                    reason="Security inspection failed; request refused safely.",
                )

            if user_finding.is_blocked:
                log_security_event(
                    detection_category=user_finding.category.value,
                    risk_level=user_finding.risk_level.value,
                    score=user_finding.score,
                    outcome="blocked",
                    action_taken=user_finding.action.value,
                    request_id=req_id,
                    session_id=session_id,
                    signals=user_finding.signals,
                    source="chat_user_prompt",
                    extra={
                        "obfuscated": user_finding.obfuscated_detected,
                        "educational_damped": user_finding.educational_context_damped,
                    },
                )
                return self._fail_closed_refusal(
                    req_id=req_id,
                    t0=t0,
                    answer=self._security.policy.user_refusal_message,
                    reason="Request blocked by prompt security policy.",
                )

            if user_finding.is_suspicious:
                log_security_event(
                    detection_category=user_finding.category.value,
                    risk_level=user_finding.risk_level.value,
                    score=user_finding.score,
                    outcome="flagged",
                    action_taken=user_finding.action.value,
                    request_id=req_id,
                    session_id=session_id,
                    signals=user_finding.signals,
                    source="chat_user_prompt",
                    extra={
                        "obfuscated": user_finding.obfuscated_detected,
                        "educational_damped": user_finding.educational_context_damped,
                    },
                )

            # Separate sanitized LLM-bound query representation.
            safe_query_for_llm = user_finding.sanitized_text if user_finding.sanitized_text is not None else clean_query

            # 2. Authorized semantic retrieval (enforces optional document allowlist BEFORE evidence gate).
            if allowed_document_ids is not None and not allowed_document_ids:
                log_security_event(
                    detection_category=DetectionCategory.AUTHORIZATION_BYPASS_ATTEMPT.value,
                    risk_level=RiskLevel.MEDIUM.value,
                    score=0.5,
                    outcome="denied_empty_scope",
                    action_taken=SecurityAction.BLOCK_REFUSE.value,
                    request_id=req_id,
                    session_id=session_id,
                    source="retrieval_authz",
                )
                return self._fail_closed_refusal(
                    req_id=req_id,
                    t0=t0,
                    answer=self._refusal_message,
                    reason="No authorized documents available for this request.",
                )

            query_vector = self._embedder.embed_query(clean_query)
            retrieved = self._authorized_search(
                query_vector,
                allowed_document_ids=allowed_document_ids,
            )

            decision = evaluate_evidence(
                clean_query,
                retrieved,
                min_score=self._min_score,
                min_lexical_overlap=self._min_lexical_overlap,
                min_keyword_matches=self._min_keyword_matches,
            )

            relevant_doc_ids = {c.document_id for c in decision.selected_chunks}
            conflicts = (
                self._conflicts.find_relevant_conflicts(
                    clean_query,
                    relevant_doc_ids,
                    allowed_document_ids=allowed_document_ids,
                )
                if decision.supported
                else []
            )

            # Persist retrieval snapshot for BOTH supported and refused answers (originals preserved).
            snapshot = RetrievalSnapshot(
                request_id=req_id,
                query=clean_query,
                supported=decision.supported,
                refusal_reason=None if decision.supported else decision.reason,
                top_score=decision.top_score,
                lexical_overlap=decision.lexical_overlap,
                keyword_matches=decision.keyword_matches,
                chunks=[
                    {
                        "chunk_id": ch.chunk_id,
                        "document_id": ch.document_id,
                        "version_id": ch.version_id,
                        "document_name": ch.document_name,
                        "category": ch.category,
                        "version_label": ch.version_label,
                        "effective_date": ch.effective_date,
                        "section": ch.section,
                        "page_number": ch.page_number,
                        "score": round(ch.score, 4),
                        "text": ch.text,
                        "used_in_context": ch in decision.selected_chunks,
                    }
                    for ch in retrieved
                ],
                conflicts_referenced=[c.conflict_id for c in conflicts],
                created_at=datetime.now(timezone.utc),
            )
            self._meta.save_retrieval(snapshot)

            if not decision.supported:
                latency_ms = int((time.perf_counter() - t0) * 1000)
                logger.info(
                    "Grounded refusal triggered (top_score=%.3f, overlap=%.2f, reason=%s).",
                    decision.top_score,
                    decision.lexical_overlap,
                    decision.reason,
                )
                return ChatResult(
                    request_id=req_id,
                    answer=self._refusal_message,
                    refused=True,
                    refusal_reason=decision.reason,
                    citations=[],
                    conflicts=[],
                    retrieved_chunks=retrieved,
                    latency_ms=latency_ms,
                    top_score=decision.top_score,
                    lexical_overlap=decision.lexical_overlap,
                )

            # 3. Inspect retrieved chunks and build a SEPARATE sanitized list for the LLM.
            # Original `retrieved` / `decision.selected_chunks` remain completely untouched.
            prompt_chunks: list[RetrievedChunk] = []
            flagged_chunk_ids: set[str] = set()
            for ch in decision.selected_chunks:
                try:
                    ch_finding = self._security.inspect_retrieved_chunk(
                        ch.text,
                        chunk_id=ch.chunk_id,
                    )
                except Exception:
                    log_security_event(
                        detection_category=DetectionCategory.SECURITY_CHECK_ERROR.value,
                        risk_level=RiskLevel.HIGH.value,
                        outcome="error",
                        action_taken=SecurityAction.FAIL_CLOSED_REFUSE.value,
                        request_id=req_id,
                        session_id=session_id,
                        source="rag_chunk_guard",
                        document_id=ch.document_id,
                    )
                    return self._fail_closed_refusal(
                        req_id=req_id,
                        t0=t0,
                        answer=self._security.policy.user_refusal_message,
                        reason="Context security inspection failed; uninspected content was withheld.",
                        retrieved_chunks=retrieved,
                        top_score=decision.top_score,
                        lexical_overlap=decision.lexical_overlap,
                    )

                if ch_finding.is_suspicious:
                    flagged_chunk_ids.add(ch.chunk_id)
                    log_security_event(
                        detection_category=ch_finding.category.value,
                        risk_level=ch_finding.risk_level.value,
                        score=ch_finding.score,
                        outcome="contained",
                        action_taken=ch_finding.action.value,
                        request_id=req_id,
                        session_id=session_id,
                        signals=ch_finding.signals,
                        source="rag_chunk_guard",
                        document_id=ch.document_id,
                        extra={
                            "chunk_id": ch.chunk_id,
                            "obfuscated": ch_finding.obfuscated_detected,
                            "educational_damped": ch_finding.educational_context_damped,
                        },
                    )
                sanitized_body = ch_finding.sanitized_text if ch_finding.sanitized_text is not None else ch.text
                prompt_chunks.append(replace(ch, text=sanitized_body))

            # 4. Secure prompt construction with clear trust boundaries.
            system_prompt, user_prompt = build_rag_prompts(
                safe_query_for_llm,
                prompt_chunks,
                conflicts,
                refusal_message=self._refusal_message,
                flagged_chunk_ids=flagged_chunk_ids,
            )
            raw_answer = self._llm.generate(system_prompt, user_prompt).strip()
            if not raw_answer:
                raw_answer = self._refusal_message

            # 5. Validate LLM output against secrets, system-prompt leaks, and unsafe directives.
            try:
                validation = self._security.validate_output(
                    raw_answer,
                    system_prompt=system_prompt,
                )
            except Exception:
                log_security_event(
                    detection_category=DetectionCategory.SECURITY_CHECK_ERROR.value,
                    risk_level=RiskLevel.HIGH.value,
                    outcome="error",
                    action_taken=SecurityAction.FAIL_CLOSED_REFUSE.value,
                    request_id=req_id,
                    session_id=session_id,
                    source="llm_output_guard",
                )
                return self._fail_closed_refusal(
                    req_id=req_id,
                    t0=t0,
                    answer=self._security.policy.output_leak_refusal_message,
                    reason="Output security validation failed; response withheld safely.",
                    retrieved_chunks=retrieved,
                    top_score=decision.top_score,
                    lexical_overlap=decision.lexical_overlap,
                )

            if not validation.safe:
                log_security_event(
                    detection_category=validation.category.value,
                    risk_level=validation.risk_level.value,
                    outcome="redacted",
                    action_taken=validation.action.value,
                    request_id=req_id,
                    session_id=session_id,
                    signals=validation.signals,
                    source="llm_output_guard",
                )
                answer = validation.output_text
                # If the whole response was replaced due to secret/prompt leak, treat as refused.
                if validation.category in (
                    DetectionCategory.OUTPUT_SECRET_LEAK,
                    DetectionCategory.OUTPUT_PROMPT_LEAK,
                ):
                    return self._fail_closed_refusal(
                        req_id=req_id,
                        t0=t0,
                        answer=answer,
                        reason=validation.reason,
                        retrieved_chunks=retrieved,
                        top_score=decision.top_score,
                        lexical_overlap=decision.lexical_overlap,
                    )
            else:
                answer = validation.output_text

            refused_by_model = self._refusal_message.lower() in answer.lower()
            citations = (
                []
                if refused_by_model
                else [
                    Citation(
                        document_id=ch.document_id,
                        document_name=ch.document_name,
                        version_label=ch.version_label,
                        section=ch.section,
                        page_number=ch.page_number,
                        score=round(ch.score, 4),
                        excerpt=truncate_text(ch.text, 320),
                    )
                    for ch in decision.selected_chunks
                ]
            )
            latency_ms = int((time.perf_counter() - t0) * 1000)
            logger.info(
                "Answered query in %dms (chunks=%d, conflicts=%d, flagged_chunks=%d, refused_by_model=%s).",
                latency_ms,
                len(citations),
                len(conflicts),
                len(flagged_chunk_ids),
                refused_by_model,
            )
            return ChatResult(
                request_id=req_id,
                answer=answer,
                refused=refused_by_model,
                refusal_reason="Model determined context was insufficient." if refused_by_model else None,
                citations=citations,
                conflicts=conflicts,
                retrieved_chunks=retrieved,
                latency_ms=latency_ms,
                top_score=decision.top_score,
                lexical_overlap=decision.lexical_overlap,
            )
        finally:
            request_id_var.reset(token)
