"""Plain text and Markdown parser preserving heading/section boundaries."""

from __future__ import annotations

import re
from pathlib import Path

from backend.app.domain.models import ParsedBlock, ParsedDocument
from backend.app.utils.text import normalize_text

_MD_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*#*$")
_NUMBERED_HEADING_RE = re.compile(r"^(\d+(?:\.\d+)*)\.\s+([A-Z][^\n]{2,90})$")


class TextMarkdownParser:
    """Parse `.txt` and `.md` files into section-tagged ParsedBlocks."""

    def parse(self, file_path: Path, filename: str) -> ParsedDocument:
        raw = file_path.read_text(encoding="utf-8", errors="replace")
        normalized = normalize_text(raw)
        file_type = file_path.suffix.lower().lstrip(".")

        blocks: list[ParsedBlock] = []
        current_section = "General"
        buffer: list[str] = []

        def flush_buffer() -> None:
            if not buffer:
                return
            text = "\n".join(buffer).strip()
            buffer.clear()
            if text:
                blocks.append(
                    ParsedBlock(
                        text=text,
                        section=current_section,
                        page_number=None,  # Text/MD files do not have real page numbers.
                        is_heading=False,
                    )
                )

        for line in normalized.split("\n"):
            stripped = line.strip()
            if not stripped:
                flush_buffer()
                continue

            md_match = _MD_HEADING_RE.match(stripped)
            num_match = None if md_match else _NUMBERED_HEADING_RE.match(stripped)

            if md_match:
                flush_buffer()
                current_section = md_match.group(2).strip()
                blocks.append(
                    ParsedBlock(
                        text=current_section,
                        section=current_section,
                        page_number=None,
                        is_heading=True,
                    )
                )
            elif num_match and not stripped.endswith((".", "?", ":")):
                flush_buffer()
                current_section = stripped
                blocks.append(
                    ParsedBlock(
                        text=current_section,
                        section=current_section,
                        page_number=None,
                        is_heading=True,
                    )
                )
            else:
                buffer.append(stripped)

        flush_buffer()
        return ParsedDocument(filename=filename, file_type=file_type, blocks=blocks, page_count=None)
