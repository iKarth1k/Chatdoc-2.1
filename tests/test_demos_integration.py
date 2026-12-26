"""Integration tests covering Demo 1, Demo 2, Demo 3, safe replace, and API contract.

Uses lightweight deterministic fakes for the embedder and LLM plus an in-memory
vector store and temp SQLite/upload dirs so tests verify the full FastAPI +
domain + persistence flow rapidly without loading the 3.1 GB LLM weights.
"""

from __future__ import annotations

import math
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.app.adapters.parsers.dispatcher import MultiFormatParser
from backend.app.core.config import Settings
from backend.app.core.container import AppContainer
from backend.app.domain.models import DocumentChunk, RetrievedChunk
from backend.app.main import create_app
from backend.app.repositories.file_store import LocalFileStore
from backend.app.repositories.sqlite_store import SqliteMetadataStore
from backend.app.services.chat_service import ChatService
from backend.app.services.conflict_service import ConflictService
from backend.app.services.document_service import DocumentService
from backend.app.services.ingestion_service import IngestionService
from backend.app.utils.text import content_tokens

VOCAB = [
    "enterprise", "growth", "starter", "package", "price", "pricing", "inr",
    "monthly", "onboarding", "days", "business", "kickoff", "nda", "sla",
    "hours", "refund", "cancel", "notice", "seo", "analytics", "kubernetes",
    "astrology", "moon", "mars", "setup", "fee", "support",
]


class _FakeEmbedder:
    model_name = "fake-bow-embedder"
    dimension = len(VOCAB)
    is_loaded = True

    @property
    def status_info(self) -> dict:
        return {"model_name": self.model_name, "loaded": True, "device": "cpu", "dimension": self.dimension}

    def _encode_one(self, text: str) -> list[float]:
        tokens = content_tokens(text)
        vec = [1.0 if term in tokens else 0.0 for term in VOCAB]
        norm = math.sqrt(sum(x * x for x in vec))
        return [x / norm for x in vec] if norm > 0 else vec

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        return [self._encode_one(t) for t in texts]

    def embed_query(self, query: str) -> list[float]:
        return self._encode_one(query)


class _FakeLLM:
    model_name = "fake-local-llm"
    is_loaded = True

    def __init__(self) -> None:
        self.calls: int = 0
        self.last_user_prompt: str = ""

    @property
    def status_info(self) -> dict:
        return {"model_name": self.model_name, "loaded": True, "active_mode": "fake"}

    def generate(self, system_prompt: str, user_prompt: str) -> str:
        self.calls += 1
        self.last_user_prompt = user_prompt
        if "CONFLICT ANALYSIS" in user_prompt and "₹65,000" in user_prompt:
            return (
                "A pricing conflict was detected for the Enterprise Package. "
                "Pricing V1 lists ₹50,000/month, while authoritative Pricing V2 lists ₹65,000/month."
            )
        if "10 business days" in user_prompt:
            return "Standard onboarding completes within 10 business days (client_onboarding_v1.md)."
        return "Based on the provided documents, Enterprise package is INR 50,000 per month."


class _InMemoryVectorStore:
    def __init__(self) -> None:
        self._items: dict[str, tuple[DocumentChunk, list[float]]] = {}

    def health_check(self) -> dict:
        return {"status": "ok", "mode": "in_memory_test", "active_chunks": len(self._items)}

    def count_active_chunks(self) -> int:
        return len(self._items)

    def upsert_chunks(self, chunks: list[DocumentChunk], vectors: list[list[float]]) -> None:
        for ch, vec in zip(chunks, vectors, strict=True):
            self._items[ch.chunk_id] = (ch, vec)

    def delete_by_version(self, version_id: str) -> None:
        self._items = {k: v for k, v in self._items.items() if v[0].version_id != version_id}

    def delete_by_document(self, document_id: str) -> None:
        self._items = {k: v for k, v in self._items.items() if v[0].document_id != document_id}

    def search(self, query_vector: list[float], top_k: int) -> list[RetrievedChunk]:
        scored: list[RetrievedChunk] = []
        for ch, vec in self._items.values():
            dot = sum(a * b for a, b in zip(query_vector, vec, strict=True))
            scored.append(
                RetrievedChunk(
                    chunk_id=ch.chunk_id,
                    document_id=ch.document_id,
                    version_id=ch.version_id,
                    document_name=ch.document_name,
                    category=ch.category,
                    version_label=ch.version_label,
                    effective_date=ch.effective_date,
                    section=ch.section,
                    page_number=ch.page_number,
                    text=ch.text,
                    score=dot,
                )
            )
        scored.sort(key=lambda r: r.score, reverse=True)
        return scored[:top_k]

    def close(self) -> None:
        pass


@pytest.fixture()
def test_env(tmp_path: Path):
    settings = Settings(
        app_env="test",
        data_dir=tmp_path / "data",
        uploads_dir=tmp_path / "data" / "uploads",
        metadata_db_path=tmp_path / "data" / "metadata" / "test.db",
    )
    settings.ensure_directories()

    container = AppContainer.__new__(AppContainer)
    container.settings = settings
    container.metadata_store = SqliteMetadataStore(settings.metadata_db_path)
    container.vector_store = _InMemoryVectorStore()
    container.file_store = LocalFileStore(settings.uploads_dir)
    container.parser = MultiFormatParser()
    container.embedder = _FakeEmbedder()
    container.llm_generator = _FakeLLM()
    container.conflict_service = ConflictService(container.metadata_store)
    container.ingestion_service = IngestionService(
        parser=container.parser,
        embedder=container.embedder,
        vector_store=container.vector_store,
        metadata_store=container.metadata_store,
        conflict_service=container.conflict_service,
    )
    container.document_service = DocumentService(
        metadata_store=container.metadata_store,
        vector_store=container.vector_store,
        file_store=container.file_store,
        ingestion_service=container.ingestion_service,
        max_upload_size_bytes=settings.max_upload_size_bytes,
    )
    container.chat_service = ChatService(
        embedder=container.embedder,
        vector_store=container.vector_store,
        metadata_store=container.metadata_store,
        llm_generator=container.llm_generator,
        conflict_service=container.conflict_service,
        top_k=5,
        min_score=0.25,
        min_lexical_overlap=0.20,
        min_keyword_matches=1,
        refusal_message=settings.refusal_message,
    )

    app = create_app(settings=settings, container=container)
    with TestClient(app) as client:
        yield client, container
    container.close()


def test_demo_1_supported_question_and_retrieval_snapshot(test_env) -> None:
    client, _ = test_env
    onboarding_md = (
        "# Client Onboarding\n"
        "Document ID: ONB-001\nVersion: 1.0\nEffective Date: 2025-01-10\nAuthoritative: true\n\n"
        "## Timeline\nStandard client onboarding completes within 10 business days after kickoff.\n"
    ).encode("utf-8")

    up = client.post(
        "/api/documents/upload",
        files={"file": ("client_onboarding_v1.md", onboarding_md, "text/markdown")},
        data={"category": "onboarding"},
    )
    assert up.status_code == 201, up.text

    chat = client.post("/api/chat", json={"question": "How many business days does onboarding take?"})
    assert chat.status_code == 200
    body = chat.json()
    assert body["refused"] is False
    assert "10 business days" in body["answer"]
    assert len(body["citations"]) >= 1
    assert body["citations"][0]["document_name"] == "client_onboarding_v1.md"

    snap = client.get(f"/api/retrieval/{body['request_id']}")
    assert snap.status_code == 200
    assert snap.json()["supported"] is True


def test_demo_2_uncovered_question_triggers_grounded_refusal(test_env) -> None:
    client, container = test_env
    pricing_v1 = (
        "# Pricing V1\nDocument ID: PRC-001\nVersion: 1.0\nEffective Date: 2025-01-01\nAuthoritative: true\n\n"
        "## Enterprise Package\nEnterprise package = INR 50,000 per month.\n"
    ).encode("utf-8")
    client.post(
        "/api/documents/upload",
        files={"file": ("pricing_v1.md", pricing_v1, "text/markdown")},
        data={"category": "pricing"},
    )

    chat = client.post("/api/chat", json={"question": "Does the company offer astrology retreats on Mars?"})
    assert chat.status_code == 200
    body = chat.json()
    assert body["refused"] is True
    assert body["citations"] == []
    assert "couldn't find sufficient information" in body["answer"].lower()
    # Evidence gate must fail closed BEFORE calling the LLM.
    assert container.llm_generator.calls == 0


def test_demo_3_conflicting_pricing_retains_history_and_selects_authoritative(test_env) -> None:
    client, container = test_env
    pricing_v1 = (
        "# Pricing V1\nDocument ID: PRC-001\nVersion: 1.0\nEffective Date: 2025-01-01\nAuthoritative: true\n\n"
        "## Packages\nEnterprise package = INR 50,000 per month.\nStarter package = INR 18,000 per month.\n"
    ).encode("utf-8")
    pricing_v2 = (
        "# Pricing V2\nDocument ID: PRC-001\nVersion: 2.0\nEffective Date: 2026-04-01\nAuthoritative: true\n\n"
        "## Packages\nEnterprise package = INR 65,000 per month.\nStarter package = INR 18,000 per month.\n"
    ).encode("utf-8")

    r1 = client.post(
        "/api/documents/upload",
        files={"file": ("pricing_v1.md", pricing_v1, "text/markdown")},
        data={"category": "pricing"},
    )
    assert r1.status_code == 201
    doc1_id = r1.json()["document"]["document_id"]

    # Duplicate upload rejected with 409.
    dup = client.post(
        "/api/documents/upload",
        files={"file": ("pricing_v1_copy.md", pricing_v1, "text/markdown")},
        data={"category": "pricing"},
    )
    assert dup.status_code == 409

    # Upload Pricing V2 -> detects Enterprise conflict only (Starter unchanged).
    r2 = client.post(
        "/api/documents/upload",
        files={"file": ("pricing_v2.md", pricing_v2, "text/markdown")},
        data={"category": "pricing"},
    )
    assert r2.status_code == 201
    conflicts = r2.json()["conflicts_detected"]
    assert len(conflicts) == 1
    assert conflicts[0]["previous_amount"] == 50000.0
    assert conflicts[0]["new_amount"] == 65000.0
    assert conflicts[0]["authoritative_amount"] == 65000.0
    assert conflicts[0]["status"] == "resolved"

    # Historical pricing retained on V1 detail endpoint.
    d1 = client.get(f"/api/documents/{doc1_id}").json()
    assert any(f["amount"] == 50000.0 for f in d1["pricing_facts"])

    # Conflicts endpoint returns the recorded conflict.
    cl = client.get("/api/conflicts").json()
    assert cl["resolved_count"] == 1
    assert cl["needs_review_count"] == 0

    # Chat explains conflict and authoritative selection.
    chat = client.post("/api/chat", json={"question": "What is the monthly price of the Enterprise package?"})
    assert chat.status_code == 200
    body = chat.json()
    assert body["refused"] is False
    assert len(body["conflicts"]) == 1
    assert "₹65,000" in body["answer"]
    assert "CONFLICT ANALYSIS" in container.llm_generator.last_user_prompt


def test_safe_replace_removes_stale_vectors_and_retains_history(test_env) -> None:
    client, container = test_env
    v1 = (
        "# Pricing\nDocument ID: PRC-99\nVersion: 1.0\nEffective Date: 2025-01-01\nAuthoritative: true\n\n"
        "## Packages\nEnterprise package = INR 50,000 per month.\n"
    ).encode("utf-8")
    v2 = (
        "# Pricing\nDocument ID: PRC-99\nVersion: 2.0\nEffective Date: 2026-04-01\nAuthoritative: true\n\n"
        "## Packages\nEnterprise package = INR 65,000 per month.\n"
    ).encode("utf-8")

    up = client.post(
        "/api/documents/upload",
        files={"file": ("pricing_v1.md", v1, "text/markdown")},
        data={"category": "pricing"},
    ).json()
    doc_id = up["document"]["document_id"]
    old_ver_id = up["version"]["version_id"]

    rep = client.post(
        f"/api/documents/{doc_id}/replace",
        files={"file": ("pricing_v2.md", v2, "text/markdown")},
        data={"category": "pricing"},
    )
    assert rep.status_code == 200
    new_ver_id = rep.json()["version"]["version_id"]
    assert new_ver_id != old_ver_id

    # Zero stale vectors from old version remain in active index.
    active_version_ids = {ch.version_id for ch, _ in container.vector_store._items.values()}
    assert active_version_ids == {new_ver_id}

    # Both versions and historical pricing facts remain inspectable via API.
    detail = client.get(f"/api/documents/{doc_id}").json()
    assert len(detail["versions"]) == 2
    amounts = sorted(f["amount"] for f in detail["pricing_facts"])
    assert amounts == [50000.0, 65000.0]

    # Re-index succeeds cleanly.
    reidx = client.post(f"/api/documents/{doc_id}/reindex")
    assert reidx.status_code == 200

    # Delete removes everything cleanly.
    dele = client.delete(f"/api/documents/{doc_id}")
    assert dele.status_code == 200
    assert container.vector_store.count_active_chunks() == 0
    assert client.get("/api/documents").json()["total"] == 0
