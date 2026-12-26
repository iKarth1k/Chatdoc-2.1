"""DOCX parser preserving Word heading styles and structured table rows."""

from __future__ import annotations

from pathlib import Path

from docx import Document as DocxDocument
from docx.oxml.table import CT_Tbl
from docx.oxml.text.paragraph import CT_P
from docx.table import Table
from docx.text.paragraph import Paragraph

from backend.app.domain.models import ParsedBlock, ParsedDocument
from backend.app.utils.text import normalize_text


def _iter_body_elements(doc: DocxDocument):
    """Yield paragraphs and tables in exact document reading order."""
    body = doc.element.body
    for child in body.iterchildren():
        if isinstance(child, CT_P):
            yield Paragraph(child, doc)
        elif isinstance(child, CT_Tbl):
            yield Table(child, doc)


class DocxParser:
    """Parse `.docx` files into heading/section-tagged ParsedBlocks."""

    def parse(self, file_path: Path, filename: str) -> ParsedDocument:
        doc = DocxDocument(str(file_path))
        blocks: list[ParsedBlock] = []
        current_section = "General"

        for element in _iter_body_elements(doc):
            if isinstance(element, Paragraph):
                text = normalize_text(element.text)
                if not text:
                    continue
                style_name = (element.style.name if element.style else "").lower()
                is_heading = style_name.startswith("heading") or style_name == "title"
                if is_heading:
                    current_section = text
                blocks.append(
                    ParsedBlock(
                        text=text,
                        section=current_section,
                        # python-docx does not expose rendered pagination without Word/LibreOffice.
                        page_number=None,
                        is_heading=is_heading,
                    )
                )
            elif isinstance(element, Table):
                rows: list[str] = []
                for row in element.rows:
                    cells = [normalize_text(cell.text) for cell in row.cells]
                    if any(cells):
                        rows.append(" | ".join(cells))
                if rows:
                    blocks.append(
                        ParsedBlock(
                            text="\n".join(rows),
                            section=current_section,
                            page_number=None,
                            is_heading=False,
                        )
                    )

        return ParsedDocument(filename=filename, file_type="docx", blocks=blocks, page_count=None)
