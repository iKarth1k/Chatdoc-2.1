"""PDF parser using PyMuPDF preserving page numbers, headings, and tables."""

from __future__ import annotations

from collections import Counter
from pathlib import Path
import re

import pymupdf

from backend.app.domain.models import ParsedBlock, ParsedDocument
from backend.app.utils.text import normalize_text

_FOOTER_PAGE_RE = re.compile(r"^page\s+\d+(?:\s+of\s+\d+)?$", re.IGNORECASE)


class PdfParser:
    """Extract page-numbered, section-aware blocks from PDF documents."""

    def parse(self, file_path: Path, filename: str) -> ParsedDocument:
        blocks: list[ParsedBlock] = []
        current_section = "General"

        with pymupdf.open(str(file_path)) as doc:
            page_count = doc.page_count
            for page_idx, page in enumerate(doc, start=1):
                # 1. Detect tables first so their smaller text does not skew body font estimation.
                table_bboxes: list[pymupdf.Rect] = []
                table_blocks: list[tuple[float, str]] = []
                try:
                    found_tables = page.find_tables()
                    for tbl in found_tables.tables:
                        rect = pymupdf.Rect(tbl.bbox)
                        extracted_rows = tbl.extract() or []
                        row_lines: list[str] = []
                        for row in extracted_rows:
                            cells = [normalize_text(cell or "") for cell in row]
                            if any(cells):
                                row_lines.append(" | ".join(cells))
                        if row_lines:
                            table_bboxes.append(rect)
                            table_blocks.append((rect.y0, "\n".join(row_lines)))
                except Exception:
                    # Table detection is best-effort; fall back to normal text flow gracefully.
                    pass

                # 2. Gather non-table text lines and estimate body font size via mode (most common size).
                page_dict = page.get_text("dict")
                body_size_counts: Counter[float] = Counter()
                raw_lines: list[tuple[float, bool, float, str]] = []

                for block in page_dict.get("blocks", []):
                    if block.get("type") != 0:
                        continue
                    for line in block.get("lines", []):
                        spans = [s for s in line.get("spans", []) if s.get("text", "").strip()]
                        if not spans:
                            continue
                        text = normalize_text("".join(s["text"] for s in spans))
                        if not text:
                            continue
                        y_pos = float(line.get("bbox", [0, 0, 0, 0])[1])
                        if _FOOTER_PAGE_RE.match(text):
                            continue
                        if y_pos > page.rect.height - 45 and ("Page " in text or "BrandStory Digital" in text):
                            continue
                        if table_bboxes and _inside_any_table(page, text, table_bboxes):
                            continue

                        max_size = max(float(s["size"]) for s in spans)
                        is_bold = any(
                            bool(int(s.get("flags", 0)) & 16) or "bold" in s.get("font", "").lower()
                            for s in spans
                        )
                        # Weight font size by character count so headings/footers never dominate.
                        body_size_counts[round(max_size * 2) / 2] += len(text)
                        raw_lines.append((max_size, is_bold, y_pos, text))

                body_size = body_size_counts.most_common(1)[0][0] if body_size_counts else 10.0

                # 3. Classify headings cleanly and merge with table blocks in reading order.
                items: list[tuple[float, str, bool]] = []
                for max_size, is_bold, y_pos, text in raw_lines:
                    is_heading = (
                        len(text) <= 95
                        and not text.endswith((".", "?", ","))
                        and "=" not in text
                        and (
                            max_size >= body_size + 0.9
                            or (is_bold and max_size >= body_size and ":" not in text)
                        )
                    )
                    items.append((y_pos, text, is_heading))

                for y_pos, tbl_text in table_blocks:
                    items.append((y_pos, tbl_text, False))

                items.sort(key=lambda entry: entry[0])

                paragraph_buf: list[str] = []

                def flush_para() -> None:
                    if not paragraph_buf:
                        return
                    merged = " ".join(paragraph_buf).strip()
                    paragraph_buf.clear()
                    if merged:
                        blocks.append(
                            ParsedBlock(
                                text=merged,
                                section=current_section,
                                page_number=page_idx,
                                is_heading=False,
                            )
                        )

                for _, text, is_heading in items:
                    if "\n" in text and "|" in text:
                        flush_para()
                        blocks.append(
                            ParsedBlock(
                                text=text,
                                section=current_section,
                                page_number=page_idx,
                                is_heading=False,
                            )
                        )
                    elif is_heading:
                        flush_para()
                        current_section = text
                        blocks.append(
                            ParsedBlock(
                                text=text,
                                section=current_section,
                                page_number=page_idx,
                                is_heading=True,
                            )
                        )
                    else:
                        paragraph_buf.append(text)
                        if text.endswith((".", "!", "?", ";")):
                            flush_para()

                flush_para()

        return ParsedDocument(filename=filename, file_type="pdf", blocks=blocks, page_count=page_count)


def _inside_any_table(page: pymupdf.Page, line_text: str, bboxes: list[pymupdf.Rect]) -> bool:
    """Return True if a short text snippet falls inside a detected table region."""
    snippet = line_text[:40].strip()
    if not snippet:
        return False
    hits = page.search_for(snippet)
    if not hits:
        return False
    for rect in hits:
        center = pymupdf.Point((rect.x0 + rect.x1) / 2, (rect.y0 + rect.y1) / 2)
        if any(bbox.contains(center) for bbox in bboxes):
            return True
    return False
