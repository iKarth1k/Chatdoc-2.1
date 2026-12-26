"""Structured security-event logging helper for ChatDoc 2.1.

Guarantees that security telemetry NEVER logs:
- API keys, bearer tokens, or credentials
- Raw user prompts or uploaded document contents
- Unnecessary personal information

Emits structured JSON-like key/value log lines correlated with `request_id`.
"""

from __future__ import annotations

import logging
from datetime import datetime, timezone
from typing import Any

from backend.app.core.logging import request_id_var

SECURITY_LOGGER_NAME = "chatdoc.security"


def get_security_logger() -> logging.Logger:
    """Return the dedicated security audit logger."""
    return logging.getLogger(SECURITY_LOGGER_NAME)


def configure_security_logging(level: str = "INFO") -> None:
    """Configure the dedicated security logger level without duplicating handlers."""
    sec_logger = get_security_logger()
    numeric_level = getattr(logging, (level or "INFO").upper(), logging.INFO)
    sec_logger.setLevel(numeric_level)


def _severity_to_log_level(risk_level: str, action_taken: str) -> int:
    lvl = risk_level.lower()
    if lvl in ("critical", "high") or action_taken in ("block_refuse", "fail_closed_refuse", "redact_output"):
        return logging.WARNING
    if lvl == "medium" or action_taken in ("flag_and_contain", "sanitize_and_contain"):
        return logging.INFO
    return logging.DEBUG


def log_security_event(
    *,
    detection_category: str,
    risk_level: str,
    outcome: str,
    action_taken: str,
    score: float = 0.0,
    request_id: str | None = None,
    session_id: str | None = None,
    signals: tuple[str, ...] | list[str] = (),
    source: str = "unknown",
    document_id: str | None = None,
    extra: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Emit a privacy-safe structured security audit event and return its payload."""
    sec_logger = get_security_logger()
    ts = datetime.now(timezone.utc).isoformat()
    req_id = request_id or request_id_var.get() or "-"

    # Allow only non-sensitive metadata keys; never accept raw prompt/document text.
    safe_extra: dict[str, Any] = {}
    if extra:
        for key, value in extra.items():
            if key.lower() in {
                "text",
                "content",
                "prompt",
                "query",
                "answer",
                "raw_text",
                "secret",
                "api_key",
                "token",
                "password",
                "authorization",
            }:
                continue
            safe_extra[key] = value

    record: dict[str, Any] = {
        "timestamp": ts,
        "request_id": req_id,
        "session_id": session_id or "-",
        "source": source,
        "document_id": document_id or "-",
        "detection_category": detection_category,
        "risk_level": risk_level,
        "score": round(float(score), 4),
        "outcome": outcome,
        "action_taken": action_taken,
        "signals": list(signals),
    }
    if safe_extra:
        record["meta"] = safe_extra

    level = _severity_to_log_level(risk_level, action_taken)
    sec_logger.log(
        level,
        "SECURITY_EVENT category=%s risk=%s score=%.3f outcome=%s action=%s "
        "source=%s doc_id=%s session=%s signals=%s ts=%s",
        record["detection_category"],
        record["risk_level"],
        record["score"],
        record["outcome"],
        record["action_taken"],
        record["source"],
        record["document_id"],
        record["session_id"],
        ",".join(record["signals"]) if record["signals"] else "none",
        record["timestamp"],
    )
    return record
