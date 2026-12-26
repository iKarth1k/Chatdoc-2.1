"""Pure ASGI HTTP request-size limit middleware for ChatDoc 2.1.

Enforces endpoint-specific maximum HTTP request body sizes before FastAPI
parses multipart forms, buffers JSON payloads, or invokes document parsing,
embedding, ingestion, or LLM pipelines.

Two complementary checks run with zero body buffering:
1. Declared ``Content-Length`` validation (handles missing, malformed,
   negative, and conflicting duplicate headers safely).
2. Streaming byte-count wrapper around ASGI ``receive()`` so chunked requests,
   requests without ``Content-Length``, or spoofed small ``Content-Length``
   headers stop immediately when the limit is crossed.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from typing import Any

from fastapi.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from backend.app.core.exceptions import (
    InvalidContentLengthError,
    RequestTooLargeError,
)
from backend.app.core.logging import request_id_var

logger = logging.getLogger(__name__)

_REPLACE_ROUTE_RE = re.compile(r"^/api/documents/[^/]+/replace$")
_STRICT_UINT_RE = re.compile(r"^[0-9]+$")


@dataclass(frozen=True)
class RequestSizePolicy:
    """Maximum permitted HTTP request body size (in bytes) per category."""

    upload_bytes: int
    chat_bytes: int
    general_bytes: int
    other_bytes: int

    def limit_for(self, category: str) -> int:
        if category == "upload":
            return self.upload_bytes
        if category == "chat":
            return self.chat_bytes
        if category == "general":
            return self.general_bytes
        return self.other_bytes


def _is_json_content_type(raw_content_type: str | None) -> bool:
    """Return True for JSON media types (used only to pick general vs other limit)."""
    if not raw_content_type:
        return False
    media_type = raw_content_type.split(";", 1)[0].strip().lower()
    return media_type == "application/json" or media_type.endswith("+json")


def classify_request_size(
    method: str,
    path: str,
    content_type: str | None = None,
) -> str | None:
    """Map an HTTP request to a size-limit category, or ``None`` if exempt.

    Classification uses exact route definitions and HTTP methods so client
    MIME types can never grant a higher upload quota to another endpoint.
    """
    upper_method = method.upper()
    if upper_method == "OPTIONS":
        return None

    normalized = path.rstrip("/") or "/"
    if normalized != "/api" and not normalized.startswith("/api/"):
        return None

    # Exempt only the exact health-check endpoint for GET/HEAD requests.
    if normalized == "/api/health" and upper_method in ("GET", "HEAD"):
        return None

    if upper_method == "POST":
        if normalized == "/api/documents/upload" or _REPLACE_ROUTE_RE.match(normalized):
            return "upload"
        if normalized == "/api/chat":
            return "chat"

    if _is_json_content_type(content_type):
        return "general"

    return "other"


def parse_content_length(header_values: list[str]) -> tuple[int | None, bool]:
    """Validate all ``Content-Length`` header values safely.

    Returns ``(parsed_length, is_valid)``:
    - No header present -> ``(None, True)``
    - Single valid non-negative integer (or identical duplicates) -> ``(n, True)``
    - Malformed, empty, negative, or conflicting duplicate headers -> ``(None, False)``
    """
    if not header_values:
        return None, True

    parsed: int | None = None
    for raw in header_values:
        # Per RFC 9110, comma-separated identical values may occur in intermediaries.
        parts = [part.strip() for part in raw.split(",")]
        for part in parts:
            # Cap length to prevent Python's >4300-digit int() ValueError on crafted headers.
            if not _STRICT_UINT_RE.match(part) or len(part) > 20:
                return None, False
            value = int(part)
            if parsed is None:
                parsed = value
            elif parsed != value:
                return None, False
    return parsed, True


def _error_response(exc: RequestTooLargeError | InvalidContentLengthError) -> JSONResponse:
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "error": {
                "code": exc.code,
                "message": exc.message,
                "details": exc.details,
                "request_id": request_id_var.get(),
            }
        },
    )


class RequestSizeLimitMiddleware:
    """Pure ASGI middleware enforcing configured HTTP request-body size limits."""

    def __init__(
        self,
        app: ASGIApp,
        *,
        policy: RequestSizePolicy,
        enabled: bool = True,
    ) -> None:
        self.app = app
        self.policy = policy
        self.enabled = enabled

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if not self.enabled or scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        method: str = scope.get("method", "")
        path: str = scope.get("path", "")

        content_length_values: list[str] = []
        content_type: str | None = None
        for raw_name, raw_value in scope.get("headers", ()):
            name = raw_name.lower()
            if name == b"content-length":
                content_length_values.append(raw_value.decode("latin-1"))
            elif name == b"content-type" and content_type is None:
                content_type = raw_value.decode("latin-1")

        category = classify_request_size(method, path, content_type)
        if category is None:
            await self.app(scope, receive, send)
            return

        declared_length, is_valid = parse_content_length(content_length_values)
        if not is_valid:
            logger.warning(
                "Rejected malformed Content-Length header: method=%s path=%s",
                method,
                path,
            )
            exc = InvalidContentLengthError("Invalid Content-Length header.")
            await _error_response(exc)(scope, receive, send)
            return

        max_bytes = self.policy.limit_for(category)
        if declared_length is not None and declared_length > max_bytes:
            logger.warning(
                "Request rejected by Content-Length limit: category=%s declared=%d max=%d method=%s path=%s",
                category,
                declared_length,
                max_bytes,
                method,
                path,
            )
            exc = RequestTooLargeError(
                "Request body exceeds the maximum permitted size.",
                details={"category": category, "max_bytes": max_bytes},
            )
            await _error_response(exc)(scope, receive, send)
            return

        # Streaming byte counter for chunked bodies, missing Content-Length, or
        # spoofed Content-Length headers smaller than the actual body sent.
        bytes_received = 0
        exceeded = False
        response_started = False

        async def limited_receive() -> Message:
            nonlocal bytes_received, exceeded
            message = await receive()
            if message["type"] == "http.request":
                body_chunk = message.get("body", b"")
                bytes_received += len(body_chunk)
                if bytes_received > max_bytes:
                    exceeded = True
                    logger.warning(
                        "Request rejected while streaming body: category=%s received>=%d max=%d method=%s path=%s",
                        category,
                        bytes_received,
                        max_bytes,
                        method,
                        path,
                    )
                    raise RequestTooLargeError(
                        "Request body exceeds the maximum permitted size.",
                        details={"category": category, "max_bytes": max_bytes},
                    )
            return message

        async def guarded_send(message: Message) -> None:
            nonlocal response_started
            # If an inner handler swallowed the streaming error and attempted to
            # send a response (e.g. 500 or 400), suppress it so we emit 413 cleanly.
            if exceeded and not response_started:
                return
            if message["type"] == "http.response.start":
                response_started = True
            await send(message)

        try:
            await self.app(scope, limited_receive, guarded_send)
        except RequestTooLargeError as exc:
            if not response_started:
                await _error_response(exc)(scope, receive, send)
            return

        if exceeded and not response_started:
            exc = RequestTooLargeError(
                "Request body exceeds the maximum permitted size.",
                details={"category": category, "max_bytes": max_bytes},
            )
            await _error_response(exc)(scope, receive, send)


def build_request_size_policy(settings: Any) -> RequestSizePolicy:
    """Build a RequestSizePolicy from typed Settings."""
    return RequestSizePolicy(
        upload_bytes=settings.request_size_limit_upload_bytes,
        chat_bytes=settings.request_size_limit_chat_bytes,
        general_bytes=settings.request_size_limit_general_bytes,
        other_bytes=settings.request_size_limit_other_bytes,
    )
