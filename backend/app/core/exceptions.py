"""Typed domain exceptions mapped to structured HTTP errors at the API boundary."""

from __future__ import annotations

from typing import Any


class ChatDocError(Exception):
    """Base exception for all expected ChatDoc 2.1 failures."""

    code: str = "internal_error"
    status_code: int = 500

    def __init__(
        self,
        message: str,
        *,
        code: str | None = None,
        status_code: int | None = None,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.message = message
        if code is not None:
            self.code = code
        if status_code is not None:
            self.status_code = status_code
        self.details = details or {}


class InvalidInputError(ChatDocError):
    code = "invalid_input"
    status_code = 400


class DocumentNotFoundError(ChatDocError):
    code = "document_not_found"
    status_code = 404


class ConflictNotFoundError(ChatDocError):
    code = "conflict_not_found"
    status_code = 404


class RetrievalNotFoundError(ChatDocError):
    code = "retrieval_not_found"
    status_code = 404


class DuplicateDocumentError(ChatDocError):
    code = "duplicate_document"
    status_code = 409


class FileTooLargeError(ChatDocError):
    code = "file_too_large"
    status_code = 413


class RequestTooLargeError(ChatDocError):
    code = "request_too_large"
    status_code = 413


class InvalidContentLengthError(ChatDocError):
    code = "invalid_content_length"
    status_code = 400


class UnsupportedFileTypeError(ChatDocError):
    code = "unsupported_file_type"
    status_code = 415


class DocumentProcessingError(ChatDocError):
    code = "document_processing_failed"
    status_code = 422


class RateLimitExceededError(ChatDocError):
    code = "rate_limit_exceeded"
    status_code = 429


class StorageLockError(ChatDocError):
    code = "storage_locked"
    status_code = 503


class VectorStoreError(ChatDocError):
    code = "vector_store_error"
    status_code = 503


class ModelUnavailableError(ChatDocError):
    code = "model_unavailable"
    status_code = 503


class ModelMemoryError(ChatDocError):
    code = "model_out_of_memory"
    status_code = 503
