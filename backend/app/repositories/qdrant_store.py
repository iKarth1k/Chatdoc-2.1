"""Docker / server Qdrant vector store repository for ChatDoc 2.1.

Connects via HTTP to the Qdrant server defined by `QDRANT_URL` (run via
`docker compose -f backend/docker-compose.yml up -d qdrant`). Exposes the visual Web Dashboard at
`<QDRANT_URL>/dashboard`.
"""

from __future__ import annotations

import logging
import threading
from typing import Any

from qdrant_client import QdrantClient
from qdrant_client.models import (
    Distance,
    FieldCondition,
    Filter,
    MatchAny,
    MatchValue,
    PointStruct,
    VectorParams,
)

from backend.app.core.exceptions import VectorStoreError
from backend.app.domain.models import DocumentChunk, RetrievedChunk

logger = logging.getLogger(__name__)


class QdrantVectorStore:
    """Thread-safe wrapper around Docker Qdrant server."""

    def __init__(
        self,
        *,
        url: str,
        collection_name: str,
        api_key: str | None = None,
        default_dimension: int = 384,
    ) -> None:
        self._url = url.rstrip("/")
        self._collection_name = collection_name
        self._default_dimension = default_dimension
        self._lock = threading.RLock()
        try:
            self._client = QdrantClient(
                url=self._url,
                api_key=api_key or None,
                timeout=10.0,
            )
            logger.info("Configured Docker Qdrant client at %s.", self._url)
        except Exception as exc:
            raise VectorStoreError(
                f"Failed to configure Qdrant client at {self._url}: {exc}"
            ) from exc

    @property
    def dashboard_url(self) -> str:
        return f"{self._url}/dashboard"

    def _ensure_collection(self, vector_size: int) -> None:
        if self._client.collection_exists(self._collection_name):
            info = self._client.get_collection(self._collection_name)
            existing_size = info.config.params.vectors.size  # type: ignore[union-attr]
            if existing_size != vector_size:
                raise VectorStoreError(
                    f"Qdrant collection '{self._collection_name}' has vector size {existing_size}, "
                    f"but embedder produced size {vector_size}. Re-create collection or match model."
                )
            return
        self._client.create_collection(
            collection_name=self._collection_name,
            vectors_config=VectorParams(size=vector_size, distance=Distance.COSINE),
        )
        logger.info(
            "Created Qdrant collection '%s' (dim=%d, distance=COSINE).",
            self._collection_name,
            vector_size,
        )

    def _wrap_error(self, action: str, exc: Exception) -> VectorStoreError:
        return VectorStoreError(
            f"Qdrant error during {action} at {self._url}. "
            f"Ensure Docker Qdrant is running (`docker compose -f backend/docker-compose.yml up -d qdrant`). Details: {exc}"
        )

    def health_check(self) -> dict[str, Any]:
        base: dict[str, Any] = {
            "mode": "docker_server",
            "url": self._url,
            "dashboard_url": self.dashboard_url,
            "collection": self._collection_name,
        }
        with self._lock:
            try:
                exists = self._client.collection_exists(self._collection_name)
                count = self.count_active_chunks() if exists else 0
                return {
                    **base,
                    "status": "ok",
                    "collection_exists": exists,
                    "active_chunks": count,
                }
            except Exception as exc:
                return {
                    **base,
                    "status": "error",
                    "error": f"Cannot reach Docker Qdrant at {self._url}: {exc}",
                }

    def count_active_chunks(self) -> int:
        with self._lock:
            try:
                if not self._client.collection_exists(self._collection_name):
                    return 0
                result = self._client.count(
                    collection_name=self._collection_name,
                    count_filter=Filter(
                        must=[FieldCondition(key="is_active", match=MatchValue(value=True))]
                    ),
                    exact=True,
                )
                return int(result.count)
            except Exception as exc:
                raise self._wrap_error("count", exc) from exc

    def upsert_chunks(self, chunks: list[DocumentChunk], vectors: list[list[float]]) -> None:
        if not chunks:
            return
        if len(chunks) != len(vectors):
            raise VectorStoreError("Chunk count does not match vector count during upsert.")

        with self._lock:
            try:
                self._ensure_collection(len(vectors[0]))
                points = [
                    PointStruct(
                        id=chunk.chunk_id,
                        vector=vector,
                        payload={
                            "chunk_id": chunk.chunk_id,
                            "document_id": chunk.document_id,
                            "version_id": chunk.version_id,
                            "document_name": chunk.document_name,
                            "category": chunk.category,
                            "version_label": chunk.version_label,
                            "effective_date": chunk.effective_date,
                            "is_authoritative": chunk.is_authoritative,
                            "chunk_index": chunk.chunk_index,
                            "section": chunk.section,
                            "page_number": chunk.page_number,
                            "text": chunk.text,
                            "is_active": True,
                        },
                    )
                    for chunk, vector in zip(chunks, vectors, strict=True)
                ]
                self._client.upsert(collection_name=self._collection_name, points=points, wait=True)
            except VectorStoreError:
                raise
            except Exception as exc:
                raise self._wrap_error("upsert", exc) from exc

    def delete_by_version(self, version_id: str) -> None:
        with self._lock:
            try:
                if not self._client.collection_exists(self._collection_name):
                    return
                self._client.delete(
                    collection_name=self._collection_name,
                    points_selector=Filter(
                        must=[FieldCondition(key="version_id", match=MatchValue(value=version_id))]
                    ),
                    wait=True,
                )
            except Exception as exc:
                raise self._wrap_error("delete_by_version", exc) from exc

    def delete_by_document(self, document_id: str) -> None:
        with self._lock:
            try:
                if not self._client.collection_exists(self._collection_name):
                    return
                self._client.delete(
                    collection_name=self._collection_name,
                    points_selector=Filter(
                        must=[FieldCondition(key="document_id", match=MatchValue(value=document_id))]
                    ),
                    wait=True,
                )
            except Exception as exc:
                raise self._wrap_error("delete_by_document", exc) from exc

    def search(
        self,
        query_vector: list[float],
        top_k: int,
        *,
        allowed_document_ids: set[str] | None = None,
    ) -> list[RetrievedChunk]:
        # Fail closed when an explicit empty allowlist is supplied.
        if allowed_document_ids is not None and not allowed_document_ids:
            return []

        must_conditions = [FieldCondition(key="is_active", match=MatchValue(value=True))]
        if allowed_document_ids is not None:
            must_conditions.append(
                FieldCondition(
                    key="document_id",
                    match=MatchAny(any=sorted(allowed_document_ids)),
                )
            )

        with self._lock:
            try:
                if not self._client.collection_exists(self._collection_name):
                    return []
                response = self._client.query_points(
                    collection_name=self._collection_name,
                    query=query_vector,
                    query_filter=Filter(must=must_conditions),
                    limit=top_k,
                    with_payload=True,
                )
            except Exception as exc:
                raise self._wrap_error("search", exc) from exc

        hits: list[RetrievedChunk] = []
        for point in response.points:
            payload = point.payload or {}
            hits.append(
                RetrievedChunk(
                    chunk_id=str(payload.get("chunk_id", point.id)),
                    document_id=str(payload.get("document_id", "")),
                    version_id=str(payload.get("version_id", "")),
                    document_name=str(payload.get("document_name", "Unknown")),
                    category=str(payload.get("category", "general")),
                    version_label=str(payload.get("version_label", "1.0")),
                    effective_date=payload.get("effective_date"),
                    section=str(payload.get("section", "General")),
                    page_number=payload.get("page_number"),
                    text=str(payload.get("text", "")),
                    score=float(point.score),
                )
            )
        return hits

    def delete_collection(self) -> None:
        """Delete the configured collection (used by isolated verification scripts)."""
        with self._lock:
            if self._client.collection_exists(self._collection_name):
                self._client.delete_collection(self._collection_name)

    def close(self) -> None:
        with self._lock:
            try:
                self._client.close()
            except Exception as exc:
                logger.warning("Error closing Qdrant client: %s", exc)
