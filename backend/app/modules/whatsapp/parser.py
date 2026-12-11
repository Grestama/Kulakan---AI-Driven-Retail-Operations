"""Deterministic WhatsApp delivery message intent & product-quantity parser."""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass, field
from typing import Literal

from app.db.models.product import Product

IntentKind = Literal["confirm", "cancel", "help", "delivery_items", "unknown"]

_YES_WORDS = {
    "ya",
    "yes",
    "ok",
    "oke",
    "setuju",
    "konfirmasi",
    "kirim",
    "lanjut",
    "betul",
    "benar",
    "y",
}
_NO_WORDS = {"batal", "cancel", "tidak", "nggak", "gak", "tolak", "ulang", "reset", "n"}
_HELP_WORDS = {"help", "bantuan", "menu", "katalog", "produk", "info", "?"}

_LEADING_HEADER_RE = re.compile(
    r"^(?:kirim(?:\s+barang)?|titip(?:\s+barang)?|setor(?:\s+barang)?|pengiriman)\s*[:\-]?\s*",
    re.IGNORECASE,
)
_BULLET_PREFIX_RE = re.compile(r"^(?:[\-\*\•]+|\d+[\.\)])\s*")
_QTY_FIRST_RE = re.compile(
    r"^(?P<qty>\d{1,6})\s*(?:(?P<unit>pcs|buah|bungkus|bks|pack|dus|box|kotak|kg|gr|liter|btl|botol|kaleng|renteng|pax)\s+)?(?P<name>.+)$",
    re.IGNORECASE,
)
_QTY_LAST_RE = re.compile(
    r"^(?P<name>.+?)\s*(?:[:\-xX\*]\s*|\s+x?\s*)(?P<qty>\d{1,6})\s*(?P<unit>pcs|buah|bungkus|bks|pack|dus|box|kotak|kg|gr|liter|btl|botol|kaleng|renteng|pax)?$",
    re.IGNORECASE,
)


def _normalize_text(value: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9\s]", " ", value.lower())).strip()


@dataclass(frozen=True, slots=True)
class MatchedDeliveryItem:
    """Resolved product & quantity line from supplier WhatsApp message."""

    product_id: uuid.UUID
    product_name: str
    unit: str
    quantity: int


@dataclass(frozen=True, slots=True)
class ParsedWhatsAppMessage:
    """Structured parse result used by WhatsAppBotService before confirmation."""

    intent: IntentKind
    matched_items: list[MatchedDeliveryItem] = field(default_factory=list)
    unmatched_lines: list[str] = field(default_factory=list)
    ambiguous_lines: list[str] = field(default_factory=list)


def classify_intent(raw_text: str) -> IntentKind | None:
    """Recognize explicit single-command confirmations, cancellations, or help commands."""
    tokens = _normalize_text(raw_text)
    if not tokens:
        return "unknown"
    if tokens in _YES_WORDS or tokens == "ya benar" or tokens == "ya betul":
        return "confirm"
    if tokens in _NO_WORDS:
        return "cancel"
    if tokens in _HELP_WORDS:
        return "help"
    return None


def _match_catalog_product(
    raw_name: str,
    catalog_products: list[Product],
) -> tuple[Product | None, list[Product]]:
    query = _normalize_text(raw_name)
    if not query:
        return None, []

    # 1. Exact normalized product name match
    for prod in catalog_products:
        if _normalize_text(prod.name) == query or _normalize_text(prod.normalized_name) == query:
            return prod, []

    # 2. Substring match
    sub_matches = [
        prod
        for prod in catalog_products
        if query in _normalize_text(prod.name) or _normalize_text(prod.name) in query
    ]
    if len(sub_matches) == 1:
        return sub_matches[0], []
    if len(sub_matches) > 1:
        # Prefer startsWith or highest token Jaccard before treating as ambiguous
        query_tokens = set(query.split())
        scored = sorted(
            sub_matches,
            key=lambda p: len(query_tokens & set(_normalize_text(p.name).split())),
            reverse=True,
        )
        top_score = len(query_tokens & set(_normalize_text(scored[0].name).split()))
        second_score = len(query_tokens & set(_normalize_text(scored[1].name).split()))
        if top_score > second_score:
            return scored[0], []
        return None, sub_matches[:3]

    # 3. Token overlap fallback (>= 1 meaningful shared token, strictly unique winner)
    query_tokens = {t for t in query.split() if len(t) >= 2}
    if not query_tokens:
        return None, []
    candidates: list[tuple[int, Product]] = []
    for prod in catalog_products:
        p_tokens = set(_normalize_text(prod.name).split())
        overlap = len(query_tokens & p_tokens)
        if overlap > 0:
            candidates.append((overlap, prod))
    if not candidates:
        return None, []
    candidates.sort(key=lambda item: item[0], reverse=True)
    if len(candidates) == 1 or candidates[0][0] > candidates[1][0]:
        return candidates[0][1], []
    tied = [p for score, p in candidates if score == candidates[0][0]]
    return None, tied[:3]


def parse_whatsapp_message(
    raw_text: str,
    catalog_products: list[Product],
) -> ParsedWhatsAppMessage:
    """Parse supplier text into intent + catalog-resolved delivery lines (or clarification)."""
    cleaned = raw_text.strip()
    if not cleaned:
        return ParsedWhatsAppMessage(intent="unknown")

    direct_intent = classify_intent(cleaned)
    if direct_intent is not None:
        return ParsedWhatsAppMessage(intent=direct_intent)

    # Split multi-line / comma / semicolon messages into candidate item chunks
    expanded_text = _LEADING_HEADER_RE.sub("", cleaned)
    raw_chunks = [chunk.strip() for chunk in re.split(r"[\n,;]+", expanded_text) if chunk.strip()]

    aggregated_by_product: dict[uuid.UUID, MatchedDeliveryItem] = {}
    unmatched: list[str] = []
    ambiguous: list[str] = []

    for chunk in raw_chunks:
        line = _BULLET_PREFIX_RE.sub("", chunk).strip()
        if not line:
            continue

        qty_str: str | None = None
        unit_hint: str | None = None
        name_part: str | None = None

        m_first = _QTY_FIRST_RE.fullmatch(line)
        m_last = _QTY_LAST_RE.fullmatch(line)
        if m_first:
            qty_str = m_first.group("qty")
            unit_hint = m_first.group("unit")
            name_part = m_first.group("name")
        elif m_last:
            qty_str = m_last.group("qty")
            unit_hint = m_last.group("unit")
            name_part = m_last.group("name")

        if not qty_str or not name_part:
            unmatched.append(line)
            continue

        qty = int(qty_str)
        if qty <= 0 or qty > 100_000:
            unmatched.append(line)
            continue

        matched_product, tied_candidates = _match_catalog_product(name_part, catalog_products)
        if matched_product is None:
            if tied_candidates:
                names = ", ".join(p.name for p in tied_candidates)
                ambiguous.append(f"{line} (maksud Anda: {names}?)")
            else:
                unmatched.append(line)
            continue

        resolved_unit = matched_product.unit or (unit_hint.strip() if unit_hint else "pcs")
        existing = aggregated_by_product.get(matched_product.id)
        if existing is not None:
            aggregated_by_product[matched_product.id] = MatchedDeliveryItem(
                product_id=matched_product.id,
                product_name=matched_product.name,
                unit=resolved_unit,
                quantity=existing.quantity + qty,
            )
        else:
            aggregated_by_product[matched_product.id] = MatchedDeliveryItem(
                product_id=matched_product.id,
                product_name=matched_product.name,
                unit=resolved_unit,
                quantity=qty,
            )

    matched_list = list(aggregated_by_product.values())
    if not matched_list and not unmatched and not ambiguous:
        return ParsedWhatsAppMessage(intent="unknown")

    return ParsedWhatsAppMessage(
        intent="delivery_items",
        matched_items=matched_list,
        unmatched_lines=unmatched,
        ambiguous_lines=ambiguous,
    )
