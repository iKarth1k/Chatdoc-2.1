"""Unit and FastAPI integration tests for HTTP request-size limits."""

from __future__ import annotations

import asyncio
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

from backend.app.adapters.parsers.dispatcher import MultiFormatParser
from backend.app.core.config import Settings
from backend.app.core.container import AppContainer
from backend.app.core.logging import request_id_var
from backend.app.core.request_size_limit import (
    RequestSizeLimitMiddleware,
    RequestSizePolicy,
    classify_request_size,
    parse_content_length,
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
    request_size_limit_enabled: bool = True,
    request_size_limit_upload_mb: int = 2,
    request_size_limit_chat_mb: int = 1,
    request_size_limit_general_mb: int = 1,
    request_size_limit_other_mb: int = 1,
    max_upload_size_mb: int = 1,
    rate_limit_enabled: bool = True,
    rate_limit_general: int = 100,
    rate_limit_upload: int = 100,
    rate_limit_chat: int = 100,
):
    settings = Settings(
        app_env="test",
        data_dir=tmp_path / "data",
        uploads_dir=tmp_path / "data" / "uploads",
        metadata_db_path=tmp_path / "data" / "metadata" / "test.db",
        max_upload_size_mb=max_upload_size_mb,
        request_size_limit_enabled=request_size_limit_enabled,
        request_size_limit_upload_mb=request_size_limit_upload_mb,
        request_size_limit_chat_mb=request_size_limit_chat_mb,
        request_size_limit_general_mb=request_size_limit_general_mb,
        request_size_limit_other_mb=request_size_limit_other_mb,
        rate_limit_enabled=rate_limit_enabled,
        rate_limit_general=rate_limit_general,
        rate_limit_upload=rate_limit_upload,
        rate_limit_chat=rate_limit_chat,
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


def _run_raw_asgi_request(
    app,
    *,
    method: str,
    path: str,
    headers: list[tuple[bytes, bytes]],
    chunks: list[bytes],
    client: tuple[str, int] = ("198.51.100.10", 50000),
) -> tuple[int, dict[str, str], bytes, int]:
    """Send a raw ASGI HTTP request without auto-setting Content-Length.

    Returns (status_code, lowercased_headers, body_bytes, chunks_delivered).
    """
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": method,
        "scheme": "http",
        "path": path,
        "raw_path": path.encode("ascii"),
        "query_string": b"",
        "headers": headers,
        "client": client,
        "server": ("testserver", 80),
    }

    sent_status = 0
    sent_headers: dict[str, str] = {}
    body_parts: list[bytes] = []
    idx = 0
    delivered = 0

    async def receive():
        nonlocal idx, delivered
        if idx < len(chunks):
            data = chunks[idx]
            idx += 1
            delivered += 1
            more = idx < len(chunks)
            return {"type": "http.request", "body": data, "more_body": more}
        return {"type": "http.disconnect"}

    async def send(message):
        nonlocal sent_status, sent_headers
        if message["type"] == "http.response.start":
            sent_status = message["status"]
            sent_headers = {
                k.decode("latin-1").lower(): v.decode("latin-1")
                for k, v in message.get("headers", ())
            }
        elif message["type"] == "http.response.body":
            body_parts.append(message.get("body", b""))

    asyncio.run(app(scope, receive, send))
    return sent_status, sent_headers, b"".join(body_parts), delivered


def _assert_413_error(status: int, payload: dict) -> None:
    assert status == 413
    assert set(payload.keys()) == {"error"}
    err = payload["error"]
    assert err["code"] == "request_too_large"
    assert err["message"] == "Request body exceeds the maximum permitted size."
    assert "details" in err
    assert "request_id" in err


# ---------------------------------------------------------------------------
# Unit tests: config validation, classification, Content-Length parsing
# ---------------------------------------------------------------------------


class TestConfigAndHelpers:
    @pytest.mark.parametrize(
        "field,bad_value",
        [
            ("request_size_limit_upload_mb", 0),
            ("request_size_limit_upload_mb", -5),
            ("request_size_limit_upload_mb", 501),
            ("request_size_limit_chat_mb", 0),
            ("request_size_limit_chat_mb", -1),
            ("request_size_limit_chat_mb", 101),
            ("request_size_limit_general_mb", 0),
            ("request_size_limit_other_mb", -2),
        ],
    )
    def test_invalid_size_config_rejected(self, field: str, bad_value: int) -> None:
        with pytest.raises(ValidationError):
            Settings(**{field: bad_value})

    def test_route_classification_is_exact(self) -> None:
        assert classify_request_size("GET", "/api/health") is None
        assert classify_request_size("HEAD", "/api/health") is None
        assert classify_request_size("GET", "/api/health/") is None
        assert classify_request_size("OPTIONS", "/api/chat") is None
        assert classify_request_size("GET", "/api/health/extra") == "other"
        assert classify_request_size("GET", "/api/healthcheck") == "other"
        assert classify_request_size("POST", "/api/health", "application/json") == "general"

        assert classify_request_size("POST", "/api/documents/upload") == "upload"
        assert classify_request_size("POST", "/api/documents/doc-1/replace") == "upload"
        assert classify_request_size("POST", "/api/documents/doc-1/reindex") == "other"
        assert (
            classify_request_size("POST", "/api/documents/doc-1/reindex", "application/json")
            == "general"
        )
        assert classify_request_size("POST", "/api/chat", "application/json") == "chat"
        assert classify_request_size("POST", "/api/chat/extra", "application/json") == "general"
        # Spoofing multipart MIME type on non-upload route must NOT grant upload limit.
        assert classify_request_size("POST", "/api/chat", "multipart/form-data") == "chat"
        assert (
            classify_request_size("POST", "/api/documents/doc-1/reindex", "multipart/form-data")
            == "other"
        )

    def test_parse_content_length_edge_cases(self) -> None:
        assert parse_content_length([]) == (None, True)
        assert parse_content_length(["0"]) == (0, True)
        assert parse_content_length(["1024"]) == (1024, True)
        assert parse_content_length(["512", "512"]) == (512, True)
        assert parse_content_length(["512, 512"]) == (512, True)

        assert parse_content_length(["-1"]) == (None, False)
        assert parse_content_length(["abc"]) == (None, False)
        assert parse_content_length(["12.5"]) == (None, False)
        assert parse_content_length(["+100"]) == (None, False)
        assert parse_content_length([""]) == (None, False)
        assert parse_content_length(["100", "200"]) == (None, False)
        assert parse_content_length(["9" * 5000]) == (None, False)


# ---------------------------------------------------------------------------
# Integration tests: limits, streaming, multipart, ordering, CORS, concurrency
# ---------------------------------------------------------------------------


def test_requests_below_limit_succeed(tmp_path: Path) -> None:
    app, container = _build_test_app(tmp_path)
    try:
        with TestClient(app) as client:
            md = b"# Policy\nVersion: 1.0\nEffective Date: 2026-01-01\nAuthoritative: true\n\nOnboarding takes 10 days.\n"
            up = client.post(
                "/api/documents/upload",
                files={"file": ("policy.md", md, "text/markdown")},
            )
            assert up.status_code == 201
            doc_id = up.json()["document"]["document_id"]

            chat = client.post("/api/chat", json={"question": "How many days does onboarding take?"})
            assert chat.status_code == 200
            assert client.get(f"/api/documents/{doc_id}").status_code == 200
            assert client.get("/api/health").status_code == 200
    finally:
        container.close()


def test_general_and_other_limits_return_413_without_reaching_handler(tmp_path: Path) -> None:
    app, container = _build_test_app(tmp_path, request_size_limit_general_mb=1, request_size_limit_other_mb=1)
    try:
        # 1 MB + 64 bytes declared Content-Length on a JSON general endpoint.
        oversized = b'{"x":"' + b"a" * (1024 * 1024) + b'"}'
        status, _, body, _ = _run_raw_asgi_request(
            app,
            method="POST",
            path="/api/documents/fake-id/reindex",
            headers=[
                (b"content-type", b"application/json"),
                (b"content-length", str(len(oversized)).encode("ascii")),
            ],
            chunks=[oversized],
        )
        _assert_413_error(status, json.loads(body))

        # Non-JSON / unexpected body on GET /api/conflicts also rejected before handler.
        status2, _, body2, _ = _run_raw_asgi_request(
            app,
            method="GET",
            path="/api/conflicts",
            headers=[(b"content-length", str(1024 * 1024 + 10).encode("ascii"))],
            chunks=[],
        )
        _assert_413_error(status2, json.loads(body2))
    finally:
        container.close()


def test_chat_endpoint_enforces_chat_limit_before_llm(tmp_path: Path) -> None:
    app, container = _build_test_app(
        tmp_path,
        request_size_limit_chat_mb=1,
        request_size_limit_upload_mb=5,
        request_size_limit_general_mb=5,
    )
    try:
        big_chat = b'{"question":"' + b"q" * (1024 * 1024 + 100) + b'"}'
        with TestClient(app) as client:
            resp = client.post(
                "/api/chat",
                content=big_chat,
                headers={"Content-Type": "application/json"},
            )
            _assert_413_error(resp.status_code, resp.json())
            assert resp.json()["error"]["details"]["category"] == "chat"
            assert container.llm_generator.calls == 0
    finally:
        container.close()


def test_upload_and_replace_enforce_upload_limit_before_service(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    app, container = _build_test_app(
        tmp_path,
        request_size_limit_upload_mb=2,
        max_upload_size_mb=2,
    )
    try:
        upload_called = False
        replace_called = False
        orig_upload = container.document_service.upload_document
        orig_replace = container.document_service.replace_document

        def spy_upload(*args, **kwargs):
            nonlocal upload_called
            upload_called = True
            return orig_upload(*args, **kwargs)

        def spy_replace(*args, **kwargs):
            nonlocal replace_called
            replace_called = True
            return orig_replace(*args, **kwargs)

        monkeypatch.setattr(container.document_service, "upload_document", spy_upload)
        monkeypatch.setattr(container.document_service, "replace_document", spy_replace)

        with TestClient(app) as client:
            # Valid small upload succeeds and establishes doc_id for replace test.
            ok_up = client.post(
                "/api/documents/upload",
                files={"file": ("small.md", b"# Small\nHello world\n", "text/markdown")},
            )
            assert ok_up.status_code == 201
            doc_id = ok_up.json()["document"]["document_id"]
            upload_called = False

            too_big = b"a" * (2 * 1024 * 1024 + 512)
            up_413 = client.post(
                "/api/documents/upload",
                files={"file": ("huge.txt", too_big, "text/plain")},
            )
            _assert_413_error(up_413.status_code, up_413.json())
            assert up_413.json()["error"]["details"]["category"] == "upload"
            assert upload_called is False

            rep_413 = client.post(
                f"/api/documents/{doc_id}/replace",
                files={"file": ("huge_v2.txt", too_big, "text/plain")},
            )
            _assert_413_error(rep_413.status_code, rep_413.json())
            assert rep_413.json()["error"]["details"]["category"] == "upload"
            assert replace_called is False
    finally:
        container.close()


def test_multipart_boundary_overhead_allowed_when_upload_limit_exceeds_file_limit(
    tmp_path: Path,
) -> None:
    # File limit = 1 MB, complete multipart request limit = 2 MB -> exactly 1 MB file passes!
    app, container = _build_test_app(
        tmp_path,
        max_upload_size_mb=1,
        request_size_limit_upload_mb=2,
    )
    try:
        exact_1mb = b"x" * (1024 * 1024)
        with TestClient(app) as client:
            resp = client.post(
                "/api/documents/upload",
                files={"file": ("exact_1mb.txt", exact_1mb, "text/plain")},
                data={"category": "policies", "version_label": "1.0"},
            )
            assert resp.status_code == 201, resp.text
            assert resp.json()["document"]["file_size_bytes"] == 1024 * 1024
    finally:
        container.close()


def test_missing_content_length_and_chunked_streaming_cannot_bypass_limit(tmp_path: Path) -> None:
    app, container = _build_test_app(tmp_path, request_size_limit_chat_mb=1)
    try:
        # 5 chunks of 300 KB (1.5 MB total), NO Content-Length header (chunked/streamed).
        chunk = b"a" * (300 * 1024)
        status, _, body, delivered = _run_raw_asgi_request(
            app,
            method="POST",
            path="/api/chat",
            headers=[
                (b"content-type", b"application/json"),
                (b"transfer-encoding", b"chunked"),
            ],
            chunks=[b'{"question":"' + chunk, chunk, chunk, chunk, chunk + b'"}'],
        )
        _assert_413_error(status, json.loads(body))
        # Must stop on chunk 4 (1.2 MB > 1 MB), NEVER reading chunk 5.
        assert delivered <= 4
        assert container.llm_generator.calls == 0

        # Spoofed small Content-Length (10 bytes) with large streamed body must also fail with 413.
        status2, _, body2, delivered2 = _run_raw_asgi_request(
            app,
            method="POST",
            path="/api/chat",
            headers=[
                (b"content-type", b"application/json"),
                (b"content-length", b"10"),
            ],
            chunks=[b'{"question":"' + chunk, chunk, chunk, chunk, chunk + b'"}'],
        )
        _assert_413_error(status2, json.loads(body2))
        assert delivered2 <= 4
    finally:
        container.close()


def test_malformed_and_negative_content_length_rejected_safely(tmp_path: Path) -> None:
    app, container = _build_test_app(tmp_path)
    try:
        for bad in (b"abc", b"-10", b"12.34", b""):
            status, _, body, delivered = _run_raw_asgi_request(
                app,
                method="POST",
                path="/api/chat",
                headers=[
                    (b"content-type", b"application/json"),
                    (b"content-length", bad),
                ],
                chunks=[b'{"question":"hello"}'],
            )
            assert status == 400
            err = json.loads(body)["error"]
            assert err["code"] == "invalid_content_length"
            assert delivered == 0
    finally:
        container.close()


def test_disabled_middleware_preserves_existing_file_validation(tmp_path: Path) -> None:
    app, container = _build_test_app(
        tmp_path,
        request_size_limit_enabled=False,
        max_upload_size_mb=1,
        request_size_limit_upload_mb=1,
    )
    try:
        with TestClient(app) as client:
            too_big = b"z" * (1024 * 1024 + 200)
            resp = client.post(
                "/api/documents/upload",
                files={"file": ("over_file_limit.txt", too_big, "text/plain")},
            )
            assert resp.status_code == 413
            # Existing validate_upload() code proves middleware was bypassed while file check remained.
            assert resp.json()["error"]["code"] == "file_too_large"
    finally:
        container.close()


def test_rate_limiting_and_existing_errors_still_work(tmp_path: Path) -> None:
    app, container = _build_test_app(
        tmp_path,
        rate_limit_enabled=True,
        rate_limit_general=2,
        rate_limit_chat=1,
    )
    try:
        with TestClient(app, client=("198.51.100.70", 50000)) as client:
            # 404 structured error remains unchanged.
            missing = client.get("/api/documents/missing-id")
            assert missing.status_code == 404
            assert missing.json()["error"]["code"] == "document_not_found"

            # 422 validation error remains unchanged.
            invalid = client.post("/api/chat", json={})
            assert invalid.status_code == 422
            assert invalid.json()["error"]["code"] == "validation_error"

            # Rate limit 429 still triggers on next chat request.
            limited = client.post("/api/chat", json={"question": "Second chat"})
            assert limited.status_code == 429
            assert limited.json()["error"]["code"] == "rate_limit_exceeded"
    finally:
        container.close()


def test_cors_and_request_id_preserved_on_413(tmp_path: Path) -> None:
    app, container = _build_test_app(tmp_path, request_size_limit_chat_mb=1)
    try:
        token = request_id_var.set("req-test-413")
        try:
            oversized = b'{"question":"' + b"a" * (1024 * 1024 + 50) + b'"}'
            status, headers, body, _ = _run_raw_asgi_request(
                app,
                method="POST",
                path="/api/chat",
                headers=[
                    (b"origin", b"http://localhost:3000"),
                    (b"content-type", b"application/json"),
                    (b"content-length", str(len(oversized)).encode("ascii")),
                ],
                chunks=[oversized],
            )
        finally:
            request_id_var.reset(token)

        payload = json.loads(body)
        _assert_413_error(status, payload)
        assert headers.get("access-control-allow-origin") == "http://localhost:3000"
        assert payload["error"]["request_id"] == "req-test-413"
    finally:
        container.close()


def test_concurrent_oversized_requests_stop_without_buffering(tmp_path: Path) -> None:
    app, container = _build_test_app(tmp_path, request_size_limit_upload_mb=2)
    try:
        # 12 concurrent requests each claiming 50 MB — none may read a single body chunk.
        def send_huge(i: int) -> tuple[int, int]:
            status, _, _, delivered = _run_raw_asgi_request(
                app,
                method="POST",
                path="/api/documents/upload",
                headers=[
                    (b"content-type", b"multipart/form-data; boundary=abc"),
                    (b"content-length", str(50 * 1024 * 1024).encode("ascii")),
                ],
                chunks=[b"x" * 65536],
                client=(f"198.51.100.{i + 1}", 50000),
            )
            return status, delivered

        with ThreadPoolExecutor(max_workers=12) as pool:
            results = list(pool.map(send_huge, range(12)))

        assert all(status == 413 for status, _ in results)
        assert all(delivered == 0 for _, delivered in results)
    finally:
        container.close()


def test_client_disconnect_handled_cleanly() -> None:
    async def run() -> int:
        called_send_status = 0

        async def inner_app(scope, receive, send):
            msg = await receive()
            assert msg["type"] == "http.disconnect"
            await send({"type": "http.response.start", "status": 499, "headers": []})
            await send({"type": "http.response.body", "body": b""})

        mw = RequestSizeLimitMiddleware(
            inner_app,
            policy=RequestSizePolicy(
                upload_bytes=1024,
                chat_bytes=512,
                general_bytes=512,
                other_bytes=512,
            ),
            enabled=True,
        )

        async def receive():
            return {"type": "http.disconnect"}

        async def send(message):
            nonlocal called_send_status
            if message["type"] == "http.response.start":
                called_send_status = message["status"]

        await mw(
            {"type": "http", "method": "POST", "path": "/api/chat", "headers": []},
            receive,
            send,
        )
        return called_send_status

    assert asyncio.run(run()) == 499
