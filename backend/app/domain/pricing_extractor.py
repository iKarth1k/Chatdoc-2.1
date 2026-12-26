"""Deterministic pricing fact extractor for versioned conflict detection.

Avoids relying on a small local LLM to parse currency amounts or package names.
Handles structured lines, table-like rows, and concise prose sentences such as:
- "Enterprise package = INR 50,000 per month"
- "Enterprise Package | INR 65,000 | Monthly"
- "The Enterprise package costs ₹50,000 per month."
- "One-Time Setup Fee = INR 15,000"
"""

from __future__ import annotations

import re
from datetime import datetime, timezone

from backend.app.domain.models import DocumentChunk, PricingFact
from backend.app.utils.hashing import new_id

_CURRENCY_AMOUNT_RE = r"(?:INR|Rs\.?|₹)\s*([\d,]+(?:\.\d{1,2})?)"

_KNOWN_ITEMS: list[tuple[str, str, re.Pattern[str]]] = [
    ("starter_package", "Starter Package", re.compile(r"\bstarter\s+(?:package|plan)\b", re.IGNORECASE)),
    ("growth_package", "Growth Package", re.compile(r"\bgrowth\s+(?:package|plan)\b", re.IGNORECASE)),
    ("enterprise_package", "Enterprise Package", re.compile(r"\benterprise\s+(?:package|plan)\b", re.IGNORECASE)),
    ("setup_fee", "One-Time Setup Fee", re.compile(r"\b(?:one[- ]time\s+)?setup\s+fee\b", re.IGNORECASE)),
    ("extra_landing_page", "Extra Landing Page Build", re.compile(r"\bextra\s+landing\s+page(?:\s+build)?\b", re.IGNORECASE)),
    ("revision_hours", "Additional Creative Revision Hours", re.compile(r"\b(?:additional\s+)?(?:creative\s+)?revision(?:\s+rounds?|\s+hours?)\b", re.IGNORECASE)),
]

# Matches an explicit price assignment near an item name (prose or pipe-separated row).
_LINE_PRICE_RE = re.compile(_CURRENCY_AMOUNT_RE, re.IGNORECASE)
_MONTHLY_RE = re.compile(r"\b(per\s+month|monthly|/\s*month|/\s*mo)\b", re.IGNORECASE)
_ANNUAL_RE = re.compile(r"\b(per\s+year|annual(?:ly)?|yearly|/\s*year|/\s*yr)\b", re.IGNORECASE)
_HOURLY_RE = re.compile(r"\b(per\s+hour|hourly|/\s*hour|/\s*hr)\b", re.IGNORECASE)
_PER_PAGE_RE = re.compile(r"\b(per\s+page|/\s*page)\b", re.IGNORECASE)
_ONE_TIME_RE = re.compile(r"\b(one[- ]time|setup\s+fee)\b", re.IGNORECASE)

# Skip historical "changed from / increased from / updated from" mentions when capturing new price.
_HISTORICAL_PREFIX_RE = re.compile(
    r"(?:changed|increased|decreased|revised|updated|previously|was|old\s+price)\s+(?:from\s+)?$",
    re.IGNORECASE,
)


def _infer_billing_cycle(text: str, item_key: str) -> str:
    if _MONTHLY_RE.search(text):
        return "monthly"
    if _ANNUAL_RE.search(text):
        return "annual"
    if _HOURLY_RE.search(text):
        return "hourly"
    if _PER_PAGE_RE.search(text):
        return "per_page"
    if _ONE_TIME_RE.search(text) or item_key == "setup_fee":
        return "one_time"
    return "monthly" if item_key.endswith("_package") else "unspecified"


def _pick_primary_amount(segment: str) -> tuple[float, int] | None:
    """Return the first non-historical INR amount in a line/sentence."""
    for match in _LINE_PRICE_RE.finditer(segment):
        prefix = segment[max(0, match.start() - 32) : match.start()]
        if _HISTORICAL_PREFIX_RE.search(prefix):
            continue
        raw_num = match.group(1).replace(",", "")
        try:
            amount = float(raw_num)
        except ValueError:
            continue
        if amount > 0:
            return amount, match.start()
    return None


def _split_candidate_segments(text: str) -> list[str]:
    """Split chunk text into lines and sentences so item-to-price pairing stays local."""
    segments: list[str] = []
    for line in text.split("\n"):
        cleaned = line.strip()
        if not cleaned:
            continue
        if "|" in cleaned:
            segments.append(cleaned)
        else:
            # Avoid splitting on abbreviations like "Rs. 20,000".
            for sent in re.split(r"(?i)(?<!\brs\.)(?<=[.!?])\s+", cleaned):
                s = sent.strip()
                if s:
                    segments.append(s)
    return segments


def extract_pricing_facts(
    chunks: list[DocumentChunk],
    *,
    doc_code: str | None = None,
) -> list[PricingFact]:
    """Extract canonical PricingFact records from document chunks.

    Deduplicates repeated mentions of the exact same (item_key, amount, billing_cycle)
    within a single version so tables + prose summaries do not create duplicate facts.
    """
    now = datetime.now(timezone.utc)
    seen: dict[tuple[str, str], PricingFact] = {}

    for chunk in chunks:
        # Restrict pricing extraction primarily to pricing-category docs or explicit pricing text.
        if chunk.category.lower() != "pricing" and not _LINE_PRICE_RE.search(chunk.text):
            continue

        for segment in _split_candidate_segments(chunk.text):
            # Ignore delta comparison phrases like "Increased from INR 50,000" when standalone.
            if not _LINE_PRICE_RE.search(segment):
                continue

            for item_key, item_label, item_pattern in _KNOWN_ITEMS:
                if not item_pattern.search(segment):
                    continue
                picked = _pick_primary_amount(segment)
                if picked is None:
                    continue
                amount, _ = picked
                cycle = _infer_billing_cycle(segment, item_key)
                dedup_key = (item_key, cycle)

                # Prefer table rows or explicit '=' definitions over incidental prose mentions.
                is_strong = ("=" in segment) or ("|" in segment)
                existing = seen.get(dedup_key)
                if existing is not None and not is_strong:
                    continue
                if existing is not None and existing.amount == amount and not is_strong:
                    continue

                seen[dedup_key] = PricingFact(
                    fact_id=new_id(),
                    document_id=chunk.document_id,
                    version_id=chunk.version_id,
                    document_name=chunk.document_name,
                    doc_code=doc_code,
                    category=chunk.category,
                    version_label=chunk.version_label,
                    effective_date=chunk.effective_date,
                    is_authoritative=chunk.is_authoritative,
                    item_key=item_key,
                    item_label=item_label,
                    currency="INR",
                    amount=amount,
                    billing_cycle=cycle,
                    section=chunk.section,
                    page_number=chunk.page_number,
                    raw_passage=segment[:400],
                    extracted_at=now,
                )

    return list(seen.values())
