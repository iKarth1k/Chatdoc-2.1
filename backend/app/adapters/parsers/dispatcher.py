"""Dispatcher routing supported document extensions to the right format parser."""

from __future__ import annotations

from pathlib import Path

from backend.app.adapters.parsers.docx_parser import DocxParser
from backend.app.adapters.parsers.pdf_parser import PdfParser
from backend.app.adapters.parsers.text_parser import TextMarkdownParser
from backend.app.core.exceptions import UnsupportedFileTypeError
from backend.app.domain.models import ParsedDocument


class MultiFormatParser:
    """Unified DocumentParser implementation supporting PDF, DOCX, TXT, and Markdown."""

    def __init__(self) -> None:
        self._pdf = PdfParser()
        self._docx = DocxParser()
        self._text = TextMarkdownParser()

    def parse(self, file_path: Path, filename: str) -> ParsedDocument:
        ext = file_path.suffix.lower()
        if ext == ".pdf":
            return self._pdf.parse(file_path, filename)
        if ext == ".docx":
            return self._docx.parse(file_path, filename)
        if ext in (".txt", ".md"):
            return self._text.parse(file_path, filename)
        raise UnsupportedFileTypeError(f"No parser registered for extension '{ext}'.")
