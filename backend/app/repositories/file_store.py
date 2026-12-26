"""Local filesystem storage preserving original uploaded documents per version."""

from __future__ import annotations

import shutil
from pathlib import Path

from backend.app.utils.validation import sanitize_filename


class LocalFileStore:
    """Stores original uploads at `<uploads_dir>/<document_id>/<version_id>_<filename>`."""

    def __init__(self, uploads_dir: Path) -> None:
        self._uploads_dir = uploads_dir
        self._uploads_dir.mkdir(parents=True, exist_ok=True)

    def save_original(
        self,
        document_id: str,
        version_id: str,
        filename: str,
        data: bytes,
    ) -> Path:
        safe_name = sanitize_filename(filename)
        doc_dir = self._uploads_dir / document_id
        doc_dir.mkdir(parents=True, exist_ok=True)
        target = doc_dir / f"{version_id}_{safe_name}"
        target.write_bytes(data)
        return target.resolve()

    def exists(self, path: str | Path) -> bool:
        return Path(path).is_file()

    def delete_document_files(self, document_id: str) -> None:
        doc_dir = self._uploads_dir / document_id
        if doc_dir.exists() and doc_dir.is_dir():
            shutil.rmtree(doc_dir)
