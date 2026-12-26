"""Pure text normalization and lightweight lexical tokenization helpers."""

from __future__ import annotations

import re
import unicodedata

# Common English function words excluded from lexical evidence checks.
STOPWORDS: frozenset[str] = frozenset(
    {
        "a", "an", "and", "are", "as", "at", "be", "been", "being", "by",
        "can", "could", "did", "do", "does", "for", "from", "had", "has",
        "have", "how", "i", "if", "in", "into", "is", "it", "its", "may",
        "me", "might", "much", "must", "my", "no", "not", "of", "on", "or",
        "our", "shall", "should", "so", "some", "such", "tell", "than",
        "that", "the", "their", "them", "then", "there", "these", "they",
        "this", "those", "to", "us", "was", "we", "were", "what", "when",
        "where", "which", "who", "whom", "why", "will", "with", "would",
        "you", "your", "please", "about", "give", "list", "show", "explain",
    }
)

_TOKEN_RE = re.compile(r"[a-z0-9]+")
_MULTI_SPACE_RE = re.compile(r"[ \t]+")
_MULTI_NEWLINE_RE = re.compile(r"\n{3,}")


def normalize_text(raw: str) -> str:
    """Normalize Unicode, line endings, and excessive whitespace while preserving paragraphs."""
    text = unicodedata.normalize("NFKC", raw)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = text.replace("\u00a0", " ")
    text = "\n".join(_MULTI_SPACE_RE.sub(" ", line).strip() for line in text.split("\n"))
    text = _MULTI_NEWLINE_RE.sub("\n\n", text)
    return text.strip()


def content_tokens(text: str) -> set[str]:
    """Extract lowercased alphanumeric content tokens excluding stopwords."""
    normalized = unicodedata.normalize("NFKC", text).lower()
    tokens = _TOKEN_RE.findall(normalized)
    return {tok for tok in tokens if tok not in STOPWORDS and len(tok) >= 2}


def truncate_text(text: str, max_chars: int) -> str:
    """Trim text cleanly at a word boundary when exceeding max_chars."""
    if len(text) <= max_chars:
        return text
    cutoff = text.rfind(" ", 0, max_chars)
    if cutoff <= 0:
        cutoff = max_chars
    return text[:cutoff].rstrip() + "..."
