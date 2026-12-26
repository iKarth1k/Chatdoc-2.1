"""Lazy singleton local embedding adapter powered by Sentence Transformers.

Attempts offline load (`local_files_only=True`) first so already-cached models
such as `all-MiniLM-L6-v2` initialize instantly without network access.
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Any

from backend.app.core.exceptions import ModelUnavailableError

logger = logging.getLogger(__name__)


class SentenceTransformerEmbedder:
    """Single-instance local embedding generator with small-batch encoding."""

    def __init__(self, model_name: str, device: str = "cpu", batch_size: int = 8) -> None:
        self._model_name = model_name
        self._device = device
        self._batch_size = batch_size
        self._lock = threading.RLock()
        self._model: Any = None
        self._dimension: int = 384
        self._load_seconds: float | None = None

    @property
    def is_loaded(self) -> bool:
        return self._model is not None

    @property
    def model_name(self) -> str:
        return self._model_name

    @property
    def dimension(self) -> int:
        return self._dimension

    @property
    def status_info(self) -> dict[str, Any]:
        return {
            "model_name": self._model_name,
            "device": self._device,
            "batch_size": self._batch_size,
            "loaded": self.is_loaded,
            "dimension": self._dimension,
            "load_seconds": self._load_seconds,
        }

    def _ensure_loaded(self) -> Any:
        if self._model is not None:
            return self._model
        with self._lock:
            if self._model is not None:
                return self._model
            t0 = time.perf_counter()
            try:
                from sentence_transformers import SentenceTransformer

                try:
                    model = SentenceTransformer(
                        self._model_name,
                        device=self._device,
                        local_files_only=True,
                    )
                    logger.info("Loaded cached embedding model '%s' on %s.", self._model_name, self._device)
                except Exception:
                    logger.info(
                        "Embedding model '%s' not found locally; downloading from Hugging Face...",
                        self._model_name,
                    )
                    model = SentenceTransformer(self._model_name, device=self._device)

                get_dim = getattr(
                    model,
                    "get_embedding_dimension",
                    model.get_sentence_embedding_dimension,
                )
                self._dimension = int(get_dim())
                self._model = model
                self._load_seconds = round(time.perf_counter() - t0, 2)
                logger.info(
                    "Embedding model ready (dim=%d, load=%.2fs).",
                    self._dimension,
                    self._load_seconds,
                )
                return self._model
            except Exception as exc:
                raise ModelUnavailableError(
                    f"Failed to load embedding model '{self._model_name}': {exc}"
                ) from exc

    def embed_texts(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        model = self._ensure_loaded()
        with self._lock:
            vectors = model.encode(
                texts,
                batch_size=self._batch_size,
                normalize_embeddings=True,
                show_progress_bar=False,
            )
        return vectors.tolist()

    def embed_query(self, query: str) -> list[float]:
        vectors = self.embed_texts([query])
        return vectors[0]
