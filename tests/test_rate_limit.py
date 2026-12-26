"""Unit and FastAPI integration tests for API rate limiting.

Each test builds an isolated Settings + AppContainer + create_app() instance so
rate-limit counters never leak between tests.
"""

from __future__ import annotations

import logging
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.app.adapters.parsers.dispatcher import MultiFormatParser
from backend.app.core.config import Settings
from backend.app.core.container import AppContainer
from backend.app.core.rate_limit import (
    RollingWindowRateLimiter,
    build_rate_limit_policies,
    classify_request,
    parse_trusted_proxies,
    resolve_client_ip,
)
from backend.app.main import create_app
from backend.app.repositories.file_store import LocalFileStore
from backend.app.repositories.sqlite_store import SqliteMetadataStore
from backend.app.services.chat_service import ChatService
from backend.app.services.conflict_service import ConflictService
from backend.app.services.document_service import DocumentService
from backend.app.services.ingestion_service import IngestionService
from tests.test_demos_integration import _FakeEmbedder, _FakeLLM, _InMemoryVectorStore


def _build_test_app(
    tmp_path: Path,
    *,
    rate_limit_enabled: bool = True,
    rate_limit_general: int = 5,
    rate_limit_upload: int = 2,
    rate_limit_chat: int = 3,
    rate_limit_window_seconds: int = 60,
    rate_limit_trusted_proxies: str = "",
):
    settings = Settings(
        app_env="test",
        data_dir=tmp_path / "data",
        uploads_dir=tmp_path / "data" / "uploads",
        metadata_db_path=tmp_path / "data" / "metadata" / "test.db",
        rate_limit_enabled=rate_limit_enabled,
        rate_limit_general=rate_limit_general,
        rate_limit_upload=rate_limit_upload,
        rate_limit_chat=rate_limit_chat,
        rate_limit_window_seconds=rate_limit_window_seconds,
        rate_limit_trusted_proxies=rate_limit_trusted_proxies,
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
    return app, container


def _md_file(name: str, marker: str) -> dict[str, tuple[str, bytes, str]]:
    content = (
        f"# Sample Doc {marker}\n"
        f"Version: 1.0\nEffective Date: 2026-01-01\nAuthoritative: true\n\n"
        f"Unique onboarding content {marker}.\n"
    ).encode("utf-8")
    return {"file": (name, content, "text/markdown")}


class _FakeClock:
    def __init__(self, start_mono: float = 100.0, start_wall: float = 1_700_000_000.0) -> None:
        self.mono = start_mono
        self.wall = start_wall

    def advance(self, seconds: float) -> None:
        self.mono += seconds
        self.wall += seconds

    def monotonic(self) -> float:
        return self.mono

    def wall_time(self) -> float:
        return self.wall


# ---------------------------------------------------------------------------
# Unit tests: classification, proxy resolution, limiter mechanics
# ---------------------------------------------------------------------------


class TestClassification:
    def test_health_exact_match_only(self) -> None:
        assert classify_request("GET", "/api/health") is None
        assert classify_request("GET", "/api/health/") is None
        assert classify_request("HEAD", "/api/health") is None
        # Similar or extended paths must NOT be exempted.
        assert classify_request("GET", "/api/health/extra") == "general"
        assert classify_request("GET", "/api/healthcheck") == "general"
        assert classify_request("POST", "/api/health") == "general"

    def test_endpoint_categories(self) -> None:
        assert classify_request("POST", "/api/chat") == "chat"
        assert classify_request("POST", "/api/chat/") == "chat"
        assert classify_request("POST", "/api/documents/upload") == "upload"
        assert classify_request("POST", "/api/documents/doc-123/replace") == "upload"
        assert classify_request("POST", "/api/documents/doc-123/reindex") == "general"
        assert classify_request("GET", "/api/documents") == "general"
        assert classify_request("GET", "/api/conflicts") == "general"
        assert classify_request("GET", "/api/retrieval/req-1") == "general"
        assert classify_request("OPTIONS", "/api/chat") is None


class TestTrustedProxyResolution:
    def test_ignores_forwarded_headers_when_no_trusted_proxies(self) -> None:
        resolved = resolve_client_ip("203.0.113.10", "198.51.100.1", "198.51.100.2", ())
        assert resolved == "203.0.113.10"

    def test_ignores_forwarded_headers_from_untrusted_peer(self) -> None:
        proxies = parse_trusted_proxies("10.0.0.0/8, 127.0.0.1")
        resolved = resolve_client_ip("203.0.113.10", "198.51.100.1", None, proxies)
        assert resolved == "203.0.113.10"

    def test_walks_right_to_left_and_ignores_spoofed_left_ip(self) -> None:
        proxies = parse_trusted_proxies("10.0.0.0/8")
        # Client 203.0.113.55 spoofed 1.2.3.4; proxy chain appended 203.0.113.55 then 10.0.0.2.
        resolved = resolve_client_ip("10.0.0.1", "1.2.3.4, 203.0.113.55, 10.0.0.2", None, proxies)
        assert resolved == "203.0.113.55"

    def test_malformed_forwarded_header_cannot_bypass(self) -> None:
        proxies = parse_trusted_proxies("10.0.0.0/8")
        assert resolve_client_ip("10.0.0.1", "1.2.3.4, not-an-ip", None, proxies) == "10.0.0.1"
        assert resolve_client_ip("10.0.0.1", "   ,  ", None, proxies) == "10.0.0.1"
        assert resolve_client_ip("10.0.0.1", "1.2.3.4," + "9" * 1100, None, proxies) == "10.0.0.1"

    def test_x_real_ip_used_when_xff_absent_and_peer_trusted(self) -> None:
        proxies = parse_trusted_proxies("10.0.0.1")
        assert resolve_client_ip("10.0.0.1", None, "198.51.100.42", proxies) == "198.51.100.42"
        assert resolve_client_ip("10.0.0.1", None, "garbage", proxies) == "10.0.0.1"

    def test_missing_peer_and_ipv4_mapped_normalization(self) -> None:
        assert resolve_client_ip(None, None, None, ()) == "unknown"
        assert resolve_client_ip("invalid-host", None, None, ()) == "unknown"
        assert resolve_client_ip("::ffff:198.51.100.9", None, None, ()) == "198.51.100.9"

    def test_invalid_trusted_proxy_entry_is_ignored(self, caplog: pytest.LogCaptureFixture) -> None:
        with caplog.at_level(logging.WARNING):
            proxies = parse_trusted_proxies("not-a-cidr, 127.0.0.1, 999.0.0.0/8")
        assert len(proxies) == 1
        assert str(proxies[0]) == "127.0.0.1/32"


class TestRollingWindowLimiterUnit:
    def test_window_resets_and_cleans_expired_buckets(self) -> None:
        clock = _FakeClock()
        policies = build_rate_limit_policies(general=2, upload=1, chat=1, window_seconds=60)
        limiter = RollingWindowRateLimiter(
            policies,
            cleanup_interval_seconds=60,
            monotonic_fn=clock.monotonic,
            wall_time_fn=clock.wall_time,
        )

        assert limiter.check("198.51.100.1", "general").allowed is True
        clock.advance(20)
        assert limiter.check("198.51.100.1", "general").allowed is True
        blocked = limiter.check("198.51.100.1", "general")
        assert blocked.allowed is False
        assert blocked.remaining == 0
        # Oldest request expires at t=160, current t=120 -> retry after 40s.
        assert blocked.retry_after == 40

        # After 40s, rolling window frees exactly 1 slot.
        clock.advance(40)
        d = limiter.check("198.51.100.1", "general")
        assert d.allowed is True
        assert d.remaining == 0

        # After another full window, cleanup purges idle buckets.
        clock.advance(61)
        assert limiter.active_bucket_count == 1
        limiter.check("198.51.100.2", "general")
        assert limiter.active_bucket_count == 1

    def test_max_buckets_bounds_memory(self) -> None:
        clock = _FakeClock()
        policies = build_rate_limit_policies(general=5, upload=2, chat=2, window_seconds=60)
        limiter = RollingWindowRateLimiter(
            policies,
            max_buckets=3,
            monotonic_fn=clock.monotonic,
            wall_time_fn=clock.wall_time,
        )
        for i in range(10):
            limiter.check(f"198.51.100.{i}", "general")
        assert limiter.active_bucket_count <= 3

    def test_concurrent_calls_cannot_exceed_limit(self) -> None:
        policies = build_rate_limit_policies(general=10, upload=10, chat=10, window_seconds=60)
        limiter = RollingWindowRateLimiter(policies)
        total_threads = 40
        barrier = threading.Barrier(total_threads)

        def worker(_: int) -> bool:
            barrier.wait()
            return limiter.check("198.51.100.77", "chat").allowed

        with ThreadPoolExecutor(max_workers=total_threads) as pool:
            results = list(pool.map(worker, range(total_threads)))

        assert sum(results) == 10
        assert results.count(False) == total_threads - 10


# ---------------------------------------------------------------------------
# Integration tests: FastAPI middleware, headers, error format, CORS, proxies
# ---------------------------------------------------------------------------


def test_requests_below_and_above_general_limit(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    app, container = _build_test_app(tmp_path, rate_limit_general=3)
    try:
        with TestClient(app, client=("198.51.100.1", 50000)) as client:
            for i in range(3):
                resp = client.get("/api/documents")
                assert resp.status_code == 200
                assert resp.headers["X-RateLimit-Limit"] == "3"
                assert resp.headers["X-RateLimit-Remaining"] == str(2 - i)
                assert int(resp.headers["X-RateLimit-Reset"]) > 0

            with caplog.at_level(logging.WARNING, logger="backend.app.core.rate_limit"):
                blocked = client.get(
                    "/api/documents",
                    headers={"Authorization": "Bearer super-secret-token", "Origin": "http://localhost:3000"},
                )

            assert blocked.status_code == 429
            assert blocked.headers["X-RateLimit-Limit"] == "3"
            assert blocked.headers["X-RateLimit-Remaining"] == "0"
            assert int(blocked.headers["Retry-After"]) >= 1
            assert int(blocked.headers["X-RateLimit-Reset"]) > 0
            # CORS headers must be attached and rate-limit headers exposed.
            assert blocked.headers.get("access-control-allow-origin") == "http://localhost:3000"
            exposed = blocked.headers.get("access-control-expose-headers", "").lower()
            assert "retry-after" in exposed
            assert "x-ratelimit-limit" in exposed

            body = blocked.json()
            assert set(body.keys()) == {"error"}
            assert body["error"]["code"] == "rate_limit_exceeded"
            assert "too many requests" in body["error"]["message"].lower()
            assert body["error"]["details"]["category"] == "general"
            assert body["error"]["details"]["limit"] == 3
            assert body["error"]["details"]["retry_after_seconds"] >= 1
            assert "request_id" in body["error"]

            # Logs must not leak raw client IP or sensitive headers.
            log_text = caplog.text
            assert "Rate limit exceeded" in log_text
            assert "198.51.100.1" not in log_text
            assert "super-secret-token" not in log_text
    finally:
        container.close()


def test_chat_and_upload_limits_are_independent_and_stricter(tmp_path: Path) -> None:
    app, container = _build_test_app(
        tmp_path,
        rate_limit_general=10,
        rate_limit_chat=2,
        rate_limit_upload=2,
    )
    try:
        with TestClient(app, client=("198.51.100.5", 50000)) as client:
            # Exhaust chat quota (2).
            for _ in range(2):
                r = client.post("/api/chat", json={"question": "What is the pricing?"})
                assert r.status_code == 200
                assert r.headers["X-RateLimit-Limit"] == "2"

            chat_blocked = client.post("/api/chat", json={"question": "Again?"})
            assert chat_blocked.status_code == 429
            assert chat_blocked.json()["error"]["details"]["category"] == "chat"

            # Upload endpoint still has its own quota (2): 1 upload + 1 replace.
            up = client.post("/api/documents/upload", files=_md_file("a.md", "A1"))
            assert up.status_code == 201
            assert up.headers["X-RateLimit-Limit"] == "2"
            doc_id = up.json()["document"]["document_id"]

            rep = client.post(f"/api/documents/{doc_id}/replace", files=_md_file("a_v2.md", "A2"))
            assert rep.status_code == 200
            assert rep.headers["X-RateLimit-Limit"] == "2"
            assert rep.headers["X-RateLimit-Remaining"] == "0"

            up_blocked = client.post("/api/documents/upload", files=_md_file("b.md", "B1"))
            assert up_blocked.status_code == 429
            assert up_blocked.json()["error"]["details"]["category"] == "upload"

            # General endpoints remain accessible with their independent quota.
            gen = client.get("/api/documents")
            assert gen.status_code == 200
            assert gen.headers["X-RateLimit-Limit"] == "10"
            assert gen.headers["X-RateLimit-Remaining"] == "9"
    finally:
        container.close()


def test_health_check_exempt_but_similar_routes_limited(tmp_path: Path) -> None:
    app, container = _build_test_app(tmp_path, rate_limit_general=1)
    try:
        with TestClient(app, client=("198.51.100.8", 50000)) as client:
            # Exhaust general quota.
            assert client.get("/api/conflicts").status_code == 200
            assert client.get("/api/conflicts").status_code == 429

            # Health remains accessible repeatedly.
            for _ in range(5):
                health = client.get("/api/health")
                assert health.status_code == 200
                assert "X-RateLimit-Limit" not in health.headers

            # Non-exact health paths stay rate-limited (429 because general is exhausted).
            assert client.get("/api/health/extra").status_code == 429
            assert client.get("/api/healthcheck").status_code == 429
    finally:
        container.close()


def test_window_resets_via_http(tmp_path: Path) -> None:
    app, container = _build_test_app(
        tmp_path,
        rate_limit_general=1,
        rate_limit_window_seconds=1,
    )
    try:
        with TestClient(app, client=("198.51.100.12", 50000)) as client:
            assert client.get("/api/conflicts").status_code == 200
            assert client.get("/api/conflicts").status_code == 429
            time.sleep(1.1)
            assert client.get("/api/conflicts").status_code == 200
    finally:
        container.close()


def test_distinct_client_ips_have_independent_buckets(tmp_path: Path) -> None:
    app, container = _build_test_app(
        tmp_path,
        rate_limit_general=1,
        rate_limit_trusted_proxies="10.0.0.1",
    )
    try:
        with TestClient(app, client=("10.0.0.1", 50000)) as client:
            r1 = client.get("/api/conflicts", headers={"X-Forwarded-For": "203.0.113.1"})
            assert r1.status_code == 200
            r2 = client.get("/api/conflicts", headers={"X-Forwarded-For": "203.0.113.1"})
            assert r2.status_code == 429

            # Different client IP behind the same trusted proxy is allowed.
            r3 = client.get("/api/conflicts", headers={"X-Forwarded-For": "203.0.113.2"})
            assert r3.status_code == 200
    finally:
        container.close()


def test_untrusted_proxy_cannot_spoof_forwarded_for(tmp_path: Path) -> None:
    app, container = _build_test_app(
        tmp_path,
        rate_limit_general=1,
        rate_limit_trusted_proxies="",
    )
    try:
        with TestClient(app, client=("203.0.113.50", 50000)) as client:
            assert client.get("/api/conflicts", headers={"X-Forwarded-For": "1.1.1.1"}).status_code == 200
            # Spoofing a different X-Forwarded-For must NOT bypass the limit.
            assert client.get("/api/conflicts", headers={"X-Forwarded-For": "2.2.2.2"}).status_code == 429
    finally:
        container.close()


def test_concurrent_http_requests_do_not_bypass_limit(tmp_path: Path) -> None:
    app, container = _build_test_app(tmp_path, rate_limit_general=5)
    try:
        with TestClient(app, client=("198.51.100.99", 50000)) as client:
            def call(_: int) -> int:
                return client.get("/api/conflicts").status_code

            with ThreadPoolExecutor(max_workers=15) as pool:
                statuses = list(pool.map(call, range(20)))

        assert statuses.count(200) == 5
        assert statuses.count(429) == 15
    finally:
        container.close()


def test_disabled_rate_limiting_allows_all_requests(tmp_path: Path) -> None:
    app, container = _build_test_app(tmp_path, rate_limit_enabled=False, rate_limit_general=1)
    try:
        with TestClient(app, client=("198.51.100.3", 50000)) as client:
            for _ in range(5):
                resp = client.get("/api/conflicts")
                assert resp.status_code == 200
                assert "X-RateLimit-Limit" not in resp.headers
    finally:
        container.close()


def test_existing_error_response_format_remains_consistent(tmp_path: Path) -> None:
    app, container = _build_test_app(tmp_path, rate_limit_general=5)
    try:
        with TestClient(app, client=("198.51.100.4", 50000)) as client:
            missing = client.get("/api/documents/does-not-exist")
            assert missing.status_code == 404
            missing_body = missing.json()
            assert missing_body["error"]["code"] == "document_not_found"
            assert "message" in missing_body["error"]
            assert "details" in missing_body["error"]
            assert "request_id" in missing_body["error"]

            invalid = client.post("/api/chat", json={})
            assert invalid.status_code == 422
            assert invalid.json()["error"]["code"] == "validation_error"
    finally:
        container.close()
