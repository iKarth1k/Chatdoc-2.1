"""Structure-aware document chunker.

Preserves meaningful heading and section boundaries first, rather than blindly
slicing text every N characters. Only when a single section exceeds `max_chars`
does it delegate sub-splitting to LangChain's RecursiveCharacterTextSplitter.
"""

from __future__ import annotations

from langchain_text_splitters import RecursiveCharacterTextSplitter

from backend.app.domain.models import DocumentChunk, ParsedBlock, ParsedDocument
from backend.app.utils.hashing import make_chunk_id


def _split_oversized_section(text: str, max_chars: int, overlap_chars: int) -> list[str]:
    """Split a long section along paragraph, sentence, then word boundaries."""
    effective_overlap = min(overlap_chars, max(0, max_chars // 3))
    splitter = RecursiveCharacterTextSplitter(
        chunk_size=max_chars,
        chunk_overlap=effective_overlap,
        separators=["\n\n", "\n", ". ", "; ", ", ", " ", ""],
        length_function=len,
        keep_separator=True,
    )
    parts = [part.strip() for part in splitter.split_text(text) if part.strip()]
    return parts or [text.strip()]


def _group_blocks_by_section(blocks: list[ParsedBlock]) -> list[tuple[str, int | None, list[str]]]:
    """Group consecutive non-heading blocks sharing the same (section, page_number)."""
    groups: list[tuple[str, int | None, list[str]]] = []
    for block in blocks:
        text = block.text.strip()
        if not text:
            continue
        section = block.section.strip() or "General"
        if block.is_heading:
            # Start a fresh group anchored to this heading; keep heading inline for retrieval clarity.
            groups.append((section, block.page_number, [text]))
            continue
        if groups and groups[-1][0] == section and groups[-1][1] == block.page_number:
            groups[-1][2].append(text)
        else:
            groups.append((section, block.page_number, [text]))
    return groups


def build_chunks(
    parsed: ParsedDocument,
    *,
    document_id: str,
    version_id: str,
    document_name: str,
    category: str,
    version_label: str,
    effective_date: str | None,
    is_authoritative: bool | None,
    max_chars: int = 1200,
    overlap_chars: int = 150,
) -> list[DocumentChunk]:
    """Convert a ParsedDocument into indexable DocumentChunk objects with provenance."""
    groups = _group_blocks_by_section(parsed.blocks)
    chunks: list[DocumentChunk] = []
    chunk_index = 0

    for section, page_number, parts in groups:
        # Drop standalone heading-only fragments if immediately empty (defensive).
        merged = "\n\n".join(parts).strip()
        if not merged:
            continue

        pieces = (
            [merged]
            if len(merged) <= max_chars
            else _split_oversized_section(merged, max_chars=max_chars, overlap_chars=overlap_chars)
        )

        # Prefix split continuations with the section title so embeddings retain context.
        for piece_idx, piece in enumerate(pieces):
            chunk_text = piece
            if piece_idx > 0 and section and section != "General" and not piece.startswith(section):
                chunk_text = f"{section}\n\n{piece}"

            chunks.append(
                DocumentChunk(
                    chunk_id=make_chunk_id(version_id, chunk_index),
                    document_id=document_id,
                    version_id=version_id,
                    document_name=document_name,
                    category=category,
                    version_label=version_label,
                    effective_date=effective_date,
                    is_authoritative=is_authoritative,
                    chunk_index=chunk_index,
                    section=section,
                    page_number=page_number,
                    text=chunk_text,
                )
            )
            chunk_index += 1

    return chunks
