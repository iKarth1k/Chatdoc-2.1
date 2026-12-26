"""File upload validation, filename sanitization, and metadata parsing utilities."""

from __future__ import annotations

import re
from datetime import date
from pathlib import Path

from backend.app.core.exceptions import (
    FileTooLargeError,
    InvalidInputError,
    UnsupportedFileTypeError,
)

ALLOWED_EXTENSIONS: frozenset[str] = frozenset({".pdf", ".docx", ".txt", ".md"})
_UNSAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9._-]+")
_SEMVER_RE = re.compile(r"^v?(\d+)(?:\.(\d+))?(?:\.(\d+))?$", re.IGNORECASE)
_META_LINE_RE = re.compile(
    r"(?im)\b(document\s+id|version|effective\s+date|authoritative(?:\s+status)?|status|category)\s*[:=]\s*([^\n|]+)"
)


def sanitize_filename(filename: str) -> str:
    """Strip directory traversal and unsafe characters from an uploaded filename."""
    base = Path(filename or "").name.strip()
    if not base:
        raise InvalidInputError("Uploaded file must have a valid filename.")
    stem = _UNSAFE_FILENAME_RE.sub("_", Path(base).stem).strip("._") or "document"
    suffix = Path(base).suffix.lower()
    return f"{stem}{suffix}"


def validate_upload(filename: str, data: bytes, max_size_bytes: int) -> tuple[str, str]:
    """Validate filename, extension, size, and basic file signature.

    Returns (sanitized_filename, lowercase_extension_without_dot).
    """
    safe_name = sanitize_filename(filename)
    ext = Path(safe_name).suffix.lower()

    if ext not in ALLOWED_EXTENSIONS:
        allowed = ", ".join(sorted(ALLOWED_EXTENSIONS))
        raise UnsupportedFileTypeError(
            f"Unsupported file format '{ext or 'unknown'}'. Allowed formats: {allowed}.",
            details={"extension": ext, "allowed": sorted(ALLOWED_EXTENSIONS)},
        )
    if not data:
        raise InvalidInputError("Uploaded file is empty.")
    if len(data) > max_size_bytes:
        max_mb = max_size_bytes // (1024 * 1024)
        raise FileTooLargeError(
            f"File exceeds maximum allowed size of {max_mb} MB.",
            details={"size_bytes": len(data), "max_size_bytes": max_size_bytes},
        )

    # Lightweight magic-byte checks to prevent disguised binary uploads.
    if ext == ".pdf" and not data.startswith(b"%PDF-"):
        raise UnsupportedFileTypeError("File has .pdf extension but invalid PDF header.")
    if ext == ".docx" and not data.startswith(b"PK\x03\x04"):
        raise UnsupportedFileTypeError("File has .docx extension but invalid DOCX/ZIP header.")
    if ext in (".txt", ".md"):
        if b"\x00" in data[:1024]:
            raise UnsupportedFileTypeError("Text/Markdown file appears to contain binary data.")

    return safe_name, ext.lstrip(".")


def parse_version_tuple(version: str | None) -> tuple[int, int, int] | None:
    """Parse version strings like '1', 'v1.2', '2.0.1' into comparable integer tuples."""
    if not version:
        return None
    match = _SEMVER_RE.match(version.strip())
    if not match:
        return None
    major = int(match.group(1))
    minor = int(match.group(2) or 0)
    patch = int(match.group(3) or 0)
    return (major, minor, patch)


def parse_iso_date(raw: str | None) -> date | None:
    """Parse YYYY-MM-DD date string strictly, returning None if absent."""
    if not raw or not raw.strip():
        return None
    try:
        return date.fromisoformat(raw.strip()[:10])
    except ValueError as exc:
        raise InvalidInputError(
            f"Invalid effective_date '{raw}'. Expected YYYY-MM-DD format."
        ) from exc


def parse_bool_flag(raw: str | None) -> bool | None:
    """Parse common boolean strings found in document headers."""
    if raw is None:
        return None
    cleaned = raw.strip().lower()
    if cleaned in ("true", "yes", "1", "authoritative"):
        return True
    if cleaned in ("false", "no", "0", "draft", "non-authoritative"):
        return False
    return None


def extract_header_metadata(text: str) -> dict[str, str]:
    """Extract optional structured header fields from the first ~1500 chars of a document."""
    sample = text[:1500]
    found: dict[str, str] = {}
    for match in _META_LINE_RE.finditer(sample):
        key = re.sub(r"\s+", "_", match.group(1).strip().lower())
        val = match.group(2).strip().rstrip(".")
        if key == "authoritative_status":
            key = "authoritative"
        found.setdefault(key, val)
    return found
