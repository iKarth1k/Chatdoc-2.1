"""SQLite repository for document metadata, version history, pricing facts,
conflicts, retrieval snapshots, and recent activity.

Uses Python's built-in `sqlite3` (zero external infrastructure, Windows-safe).
WAL mode allows safe concurrent reads from FastAPI endpoints while writes serialize.
"""

from __future__ import annotations

import json
import sqlite3
import threading
from datetime import datetime, timezone
from pathlib import Path

from backend.app.domain.models import (
    ActivityEvent,
    ConflictRecord,
    ConflictStatus,
    DocumentRecord,
    DocumentStatus,
    DocumentVersion,
    PricingFact,
    RetrievalSnapshot,
)

_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS documents (
    document_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    category TEXT NOT NULL,
    doc_code TEXT,
    current_version_id TEXT,
    current_version_label TEXT NOT NULL,
    effective_date TEXT,
    is_authoritative INTEGER,
    status TEXT NOT NULL,
    chunk_count INTEGER NOT NULL DEFAULT 0,
    file_type TEXT NOT NULL,
    file_size_bytes INTEGER NOT NULL,
    content_hash TEXT NOT NULL,
    page_count INTEGER,
    last_error TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_documents_hash ON documents(content_hash);
CREATE INDEX IF NOT EXISTS idx_documents_code ON documents(doc_code);

CREATE TABLE IF NOT EXISTS document_versions (
    version_id TEXT PRIMARY KEY,
    document_id TEXT NOT NULL REFERENCES documents(document_id) ON DELETE CASCADE,
    version_label TEXT NOT NULL,
    filename TEXT NOT NULL,
    stored_path TEXT NOT NULL,
    content_hash TEXT NOT NULL,
    file_type TEXT NOT NULL,
    file_size_bytes INTEGER NOT NULL,
    page_count INTEGER,
    effective_date TEXT,
    is_authoritative INTEGER,
    status TEXT NOT NULL,
    is_active INTEGER NOT NULL DEFAULT 0,
    chunk_count INTEGER NOT NULL DEFAULT 0,
    uploaded_at TEXT NOT NULL,
    last_error TEXT
);

CREATE INDEX IF NOT EXISTS idx_versions_doc ON document_versions(document_id);

CREATE TABLE IF NOT EXISTS pricing_facts (
    fact_id TEXT PRIMARY KEY,
    document_id TEXT NOT NULL REFERENCES documents(document_id) ON DELETE CASCADE,
    version_id TEXT NOT NULL REFERENCES document_versions(version_id) ON DELETE CASCADE,
    document_name TEXT NOT NULL,
    doc_code TEXT,
    category TEXT NOT NULL,
    version_label TEXT NOT NULL,
    effective_date TEXT,
    is_authoritative INTEGER,
    item_key TEXT NOT NULL,
    item_label TEXT NOT NULL,
    currency TEXT NOT NULL,
    amount REAL NOT NULL,
    billing_cycle TEXT NOT NULL,
    section TEXT NOT NULL,
    page_number INTEGER,
    raw_passage TEXT NOT NULL,
    extracted_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_pricing_item ON pricing_facts(item_key);
CREATE INDEX IF NOT EXISTS idx_pricing_version ON pricing_facts(version_id);

CREATE TABLE IF NOT EXISTS conflicts (
    conflict_id TEXT PRIMARY KEY,
    item_key TEXT NOT NULL,
    item_label TEXT NOT NULL,
    currency TEXT NOT NULL,
    previous_amount REAL NOT NULL,
    new_amount REAL NOT NULL,
    billing_cycle TEXT NOT NULL,
    previous_document_id TEXT NOT NULL,
    previous_version_id TEXT NOT NULL,
    previous_document_name TEXT NOT NULL,
    previous_version_label TEXT NOT NULL,
    previous_effective_date TEXT,
    previous_passage TEXT NOT NULL,
    new_document_id TEXT NOT NULL,
    new_version_id TEXT NOT NULL,
    new_document_name TEXT NOT NULL,
    new_version_label TEXT NOT NULL,
    new_effective_date TEXT,
    new_passage TEXT NOT NULL,
    status TEXT NOT NULL,
    authoritative_version_id TEXT,
    authoritative_document_name TEXT,
    authoritative_amount REAL,
    resolution_reason TEXT NOT NULL,
    detected_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_conflicts_detected ON conflicts(detected_at DESC);

CREATE TABLE IF NOT EXISTS retrievals (
    request_id TEXT PRIMARY KEY,
    query TEXT NOT NULL,
    supported INTEGER NOT NULL,
    refusal_reason TEXT,
    top_score REAL NOT NULL,
    lexical_overlap REAL NOT NULL,
    keyword_matches INTEGER NOT NULL,
    chunks_json TEXT NOT NULL,
    conflicts_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS activity_events (
    event_id TEXT PRIMARY KEY,
    event_type TEXT NOT NULL,
    document_id TEXT,
    document_name TEXT,
    message TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_activity_created ON activity_events(created_at DESC);
"""


def _bool_to_int(value: bool | None) -> int | None:
    if value is None:
        return None
    return 1 if value else 0


def _int_to_bool(value: int | None) -> bool | None:
    if value is None:
        return None
    return bool(value)


def _dt_to_iso(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    return value.isoformat()


def _iso_to_dt(value: str) -> datetime:
    dt = datetime.fromisoformat(value)
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


class SqliteMetadataStore:
    """Thread-safe SQLite metadata repository."""

    def __init__(self, db_path: Path) -> None:
        self._db_path = db_path
        self._db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(str(db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            self._conn.execute("PRAGMA foreign_keys = ON;")
            self._conn.execute("PRAGMA journal_mode = WAL;")
            self._conn.executescript(_SCHEMA_SQL)
            self._conn.commit()

    def _row_to_document(self, row: sqlite3.Row) -> DocumentRecord:
        return DocumentRecord(
            document_id=row["document_id"],
            name=row["name"],
            category=row["category"],
            doc_code=row["doc_code"],
            current_version_id=row["current_version_id"],
            current_version_label=row["current_version_label"],
            effective_date=row["effective_date"],
            is_authoritative=_int_to_bool(row["is_authoritative"]),
            status=DocumentStatus(row["status"]),
            chunk_count=row["chunk_count"],
            file_type=row["file_type"],
            file_size_bytes=row["file_size_bytes"],
            content_hash=row["content_hash"],
            page_count=row["page_count"],
            last_error=row["last_error"],
            created_at=_iso_to_dt(row["created_at"]),
            updated_at=_iso_to_dt(row["updated_at"]),
        )

    def _row_to_version(self, row: sqlite3.Row) -> DocumentVersion:
        return DocumentVersion(
            version_id=row["version_id"],
            document_id=row["document_id"],
            version_label=row["version_label"],
            filename=row["filename"],
            stored_path=row["stored_path"],
            content_hash=row["content_hash"],
            file_type=row["file_type"],
            file_size_bytes=row["file_size_bytes"],
            page_count=row["page_count"],
            effective_date=row["effective_date"],
            is_authoritative=_int_to_bool(row["is_authoritative"]),
            status=DocumentStatus(row["status"]),
            is_active=bool(row["is_active"]),
            chunk_count=row["chunk_count"],
            uploaded_at=_iso_to_dt(row["uploaded_at"]),
            last_error=row["last_error"],
        )

    def _row_to_pricing_fact(self, row: sqlite3.Row) -> PricingFact:
        return PricingFact(
            fact_id=row["fact_id"],
            document_id=row["document_id"],
            version_id=row["version_id"],
            document_name=row["document_name"],
            doc_code=row["doc_code"],
            category=row["category"],
            version_label=row["version_label"],
            effective_date=row["effective_date"],
            is_authoritative=_int_to_bool(row["is_authoritative"]),
            item_key=row["item_key"],
            item_label=row["item_label"],
            currency=row["currency"],
            amount=row["amount"],
            billing_cycle=row["billing_cycle"],
            section=row["section"],
            page_number=row["page_number"],
            raw_passage=row["raw_passage"],
            extracted_at=_iso_to_dt(row["extracted_at"]),
        )

    def _row_to_conflict(self, row: sqlite3.Row) -> ConflictRecord:
        return ConflictRecord(
            conflict_id=row["conflict_id"],
            item_key=row["item_key"],
            item_label=row["item_label"],
            currency=row["currency"],
            previous_amount=row["previous_amount"],
            new_amount=row["new_amount"],
            billing_cycle=row["billing_cycle"],
            previous_document_id=row["previous_document_id"],
            previous_version_id=row["previous_version_id"],
            previous_document_name=row["previous_document_name"],
            previous_version_label=row["previous_version_label"],
            previous_effective_date=row["previous_effective_date"],
            previous_passage=row["previous_passage"],
            new_document_id=row["new_document_id"],
            new_version_id=row["new_version_id"],
            new_document_name=row["new_document_name"],
            new_version_label=row["new_version_label"],
            new_effective_date=row["new_effective_date"],
            new_passage=row["new_passage"],
            status=ConflictStatus(row["status"]),
            authoritative_version_id=row["authoritative_version_id"],
            authoritative_document_name=row["authoritative_document_name"],
            authoritative_amount=row["authoritative_amount"],
            resolution_reason=row["resolution_reason"],
            detected_at=_iso_to_dt(row["detected_at"]),
        )

    def upsert_document(self, doc: DocumentRecord) -> None:
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO documents (
                    document_id, name, category, doc_code, current_version_id,
                    current_version_label, effective_date, is_authoritative, status,
                    chunk_count, file_type, file_size_bytes, content_hash, page_count,
                    last_error, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(document_id) DO UPDATE SET
                    name = excluded.name,
                    category = excluded.category,
                    doc_code = excluded.doc_code,
                    current_version_id = excluded.current_version_id,
                    current_version_label = excluded.current_version_label,
                    effective_date = excluded.effective_date,
                    is_authoritative = excluded.is_authoritative,
                    status = excluded.status,
                    chunk_count = excluded.chunk_count,
                    file_type = excluded.file_type,
                    file_size_bytes = excluded.file_size_bytes,
                    content_hash = excluded.content_hash,
                    page_count = excluded.page_count,
                    last_error = excluded.last_error,
                    updated_at = excluded.updated_at
                """,
                (
                    doc.document_id,
                    doc.name,
                    doc.category,
                    doc.doc_code,
                    doc.current_version_id,
                    doc.current_version_label,
                    doc.effective_date,
                    _bool_to_int(doc.is_authoritative),
                    doc.status.value,
                    doc.chunk_count,
                    doc.file_type,
                    doc.file_size_bytes,
                    doc.content_hash,
                    doc.page_count,
                    doc.last_error,
                    _dt_to_iso(doc.created_at),
                    _dt_to_iso(doc.updated_at),
                ),
            )
            self._conn.commit()

    def get_document(self, document_id: str) -> DocumentRecord | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM documents WHERE document_id = ?", (document_id,)
            ).fetchone()
        return self._row_to_document(row) if row else None

    def find_document_by_hash(self, content_hash: str) -> DocumentRecord | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM documents WHERE content_hash = ? LIMIT 1", (content_hash,)
            ).fetchone()
        return self._row_to_document(row) if row else None

    def find_document_by_doc_code(self, doc_code: str) -> DocumentRecord | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM documents WHERE doc_code = ? ORDER BY updated_at DESC LIMIT 1",
                (doc_code,),
            ).fetchone()
        return self._row_to_document(row) if row else None

    def list_documents(self) -> list[DocumentRecord]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM documents ORDER BY updated_at DESC"
            ).fetchall()
        return [self._row_to_document(r) for r in rows]

    def delete_document(self, document_id: str) -> None:
        with self._lock:
            self._conn.execute(
                "DELETE FROM conflicts WHERE previous_document_id = ? OR new_document_id = ?",
                (document_id, document_id),
            )
            self._conn.execute("DELETE FROM documents WHERE document_id = ?", (document_id,))
            self._conn.commit()

    def save_version(self, version: DocumentVersion) -> None:
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO document_versions (
                    version_id, document_id, version_label, filename, stored_path,
                    content_hash, file_type, file_size_bytes, page_count, effective_date,
                    is_authoritative, status, is_active, chunk_count, uploaded_at, last_error
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(version_id) DO UPDATE SET
                    status = excluded.status,
                    is_active = excluded.is_active,
                    chunk_count = excluded.chunk_count,
                    page_count = excluded.page_count,
                    effective_date = excluded.effective_date,
                    is_authoritative = excluded.is_authoritative,
                    last_error = excluded.last_error
                """,
                (
                    version.version_id,
                    version.document_id,
                    version.version_label,
                    version.filename,
                    version.stored_path,
                    version.content_hash,
                    version.file_type,
                    version.file_size_bytes,
                    version.page_count,
                    version.effective_date,
                    _bool_to_int(version.is_authoritative),
                    version.status.value,
                    1 if version.is_active else 0,
                    version.chunk_count,
                    _dt_to_iso(version.uploaded_at),
                    version.last_error,
                ),
            )
            self._conn.commit()

    def get_version(self, version_id: str) -> DocumentVersion | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM document_versions WHERE version_id = ?", (version_id,)
            ).fetchone()
        return self._row_to_version(row) if row else None

    def list_versions(self, document_id: str) -> list[DocumentVersion]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM document_versions WHERE document_id = ? ORDER BY uploaded_at DESC",
                (document_id,),
            ).fetchall()
        return [self._row_to_version(r) for r in rows]

    def mark_other_versions_inactive(self, document_id: str, active_version_id: str) -> None:
        with self._lock:
            self._conn.execute(
                """
                UPDATE document_versions
                SET is_active = 0,
                    status = CASE WHEN status = 'indexed' THEN 'superseded' ELSE status END
                WHERE document_id = ? AND version_id != ?
                """,
                (document_id, active_version_id),
            )
            self._conn.commit()

    def replace_pricing_facts_for_version(self, version_id: str, facts: list[PricingFact]) -> None:
        with self._lock:
            self._conn.execute("DELETE FROM pricing_facts WHERE version_id = ?", (version_id,))
            self._conn.executemany(
                """
                INSERT INTO pricing_facts (
                    fact_id, document_id, version_id, document_name, doc_code, category,
                    version_label, effective_date, is_authoritative, item_key, item_label,
                    currency, amount, billing_cycle, section, page_number, raw_passage, extracted_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        f.fact_id,
                        f.document_id,
                        f.version_id,
                        f.document_name,
                        f.doc_code,
                        f.category,
                        f.version_label,
                        f.effective_date,
                        _bool_to_int(f.is_authoritative),
                        f.item_key,
                        f.item_label,
                        f.currency,
                        f.amount,
                        f.billing_cycle,
                        f.section,
                        f.page_number,
                        f.raw_passage,
                        _dt_to_iso(f.extracted_at),
                    )
                    for f in facts
                ],
            )
            self._conn.commit()

    def list_all_pricing_facts(self) -> list[PricingFact]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM pricing_facts ORDER BY extracted_at ASC"
            ).fetchall()
        return [self._row_to_pricing_fact(r) for r in rows]

    def list_pricing_facts_for_item(self, item_key: str) -> list[PricingFact]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM pricing_facts WHERE item_key = ? ORDER BY extracted_at ASC",
                (item_key,),
            ).fetchall()
        return [self._row_to_pricing_fact(r) for r in rows]

    def list_pricing_facts_for_version(self, version_id: str) -> list[PricingFact]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM pricing_facts WHERE version_id = ? ORDER BY item_key ASC",
                (version_id,),
            ).fetchall()
        return [self._row_to_pricing_fact(r) for r in rows]

    def save_conflict(self, conflict: ConflictRecord) -> None:
        with self._lock:
            # Avoid duplicate records for the exact same (item, previous_version, new_version).
            self._conn.execute(
                """
                DELETE FROM conflicts
                WHERE item_key = ? AND previous_version_id = ? AND new_version_id = ?
                """,
                (conflict.item_key, conflict.previous_version_id, conflict.new_version_id),
            )
            self._conn.execute(
                """
                INSERT INTO conflicts (
                    conflict_id, item_key, item_label, currency, previous_amount, new_amount,
                    billing_cycle, previous_document_id, previous_version_id,
                    previous_document_name, previous_version_label, previous_effective_date,
                    previous_passage, new_document_id, new_version_id, new_document_name,
                    new_version_label, new_effective_date, new_passage, status,
                    authoritative_version_id, authoritative_document_name,
                    authoritative_amount, resolution_reason, detected_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    conflict.conflict_id,
                    conflict.item_key,
                    conflict.item_label,
                    conflict.currency,
                    conflict.previous_amount,
                    conflict.new_amount,
                    conflict.billing_cycle,
                    conflict.previous_document_id,
                    conflict.previous_version_id,
                    conflict.previous_document_name,
                    conflict.previous_version_label,
                    conflict.previous_effective_date,
                    conflict.previous_passage,
                    conflict.new_document_id,
                    conflict.new_version_id,
                    conflict.new_document_name,
                    conflict.new_version_label,
                    conflict.new_effective_date,
                    conflict.new_passage,
                    conflict.status.value,
                    conflict.authoritative_version_id,
                    conflict.authoritative_document_name,
                    conflict.authoritative_amount,
                    conflict.resolution_reason,
                    _dt_to_iso(conflict.detected_at),
                ),
            )
            self._conn.commit()

    def delete_conflicts_involving_version(self, version_id: str) -> None:
        with self._lock:
            self._conn.execute(
                "DELETE FROM conflicts WHERE previous_version_id = ? OR new_version_id = ?",
                (version_id, version_id),
            )
            self._conn.commit()

    def list_conflicts(self) -> list[ConflictRecord]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM conflicts ORDER BY detected_at DESC"
            ).fetchall()
        return [self._row_to_conflict(r) for r in rows]

    def get_conflict(self, conflict_id: str) -> ConflictRecord | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM conflicts WHERE conflict_id = ?", (conflict_id,)
            ).fetchone()
        return self._row_to_conflict(row) if row else None

    def save_retrieval(self, snapshot: RetrievalSnapshot) -> None:
        with self._lock:
            self._conn.execute(
                """
                INSERT OR REPLACE INTO retrievals (
                    request_id, query, supported, refusal_reason, top_score,
                    lexical_overlap, keyword_matches, chunks_json, conflicts_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    snapshot.request_id,
                    snapshot.query,
                    1 if snapshot.supported else 0,
                    snapshot.refusal_reason,
                    snapshot.top_score,
                    snapshot.lexical_overlap,
                    snapshot.keyword_matches,
                    json.dumps(snapshot.chunks, ensure_ascii=False),
                    json.dumps(snapshot.conflicts_referenced, ensure_ascii=False),
                    _dt_to_iso(snapshot.created_at),
                ),
            )
            self._conn.commit()

    def get_retrieval(self, request_id: str) -> RetrievalSnapshot | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM retrievals WHERE request_id = ?", (request_id,)
            ).fetchone()
        if not row:
            return None
        return RetrievalSnapshot(
            request_id=row["request_id"],
            query=row["query"],
            supported=bool(row["supported"]),
            refusal_reason=row["refusal_reason"],
            top_score=row["top_score"],
            lexical_overlap=row["lexical_overlap"],
            keyword_matches=row["keyword_matches"],
            chunks=json.loads(row["chunks_json"]),
            conflicts_referenced=json.loads(row["conflicts_json"]),
            created_at=_iso_to_dt(row["created_at"]),
        )

    def log_activity(self, event: ActivityEvent) -> None:
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO activity_events (
                    event_id, event_type, document_id, document_name, message, created_at
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    event.event_id,
                    event.event_type,
                    event.document_id,
                    event.document_name,
                    event.message,
                    _dt_to_iso(event.created_at),
                ),
            )
            self._conn.commit()

    def list_activity(self, limit: int = 20) -> list[ActivityEvent]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM activity_events ORDER BY created_at DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [
            ActivityEvent(
                event_id=r["event_id"],
                event_type=r["event_type"],
                document_id=r["document_id"],
                document_name=r["document_name"],
                message=r["message"],
                created_at=_iso_to_dt(r["created_at"]),
            )
            for r in rows
        ]

    def close(self) -> None:
        with self._lock:
            self._conn.close()
