"""Deterministic hashing and ID generation utilities."""

from __future__ import annotations

import hashlib
import uuid

_CHUNK_NAMESPACE = uuid.UUID("7f3b9a10-2c4d-4e5f-8a9b-0c1d2e3f4a5b")


def sha256_bytes(data: bytes) -> str:
    """Return hex SHA-256 digest for raw file bytes."""
    return hashlib.sha256(data).hexdigest()


def make_chunk_id(version_id: str, chunk_index: int) -> str:
    """Generate a deterministic UUID string compatible with Qdrant point IDs."""
    return str(uuid.uuid5(_CHUNK_NAMESPACE, f"{version_id}:{chunk_index}"))


def new_id() -> str:
    """Generate a random UUID4 string."""
    return str(uuid.uuid4())
