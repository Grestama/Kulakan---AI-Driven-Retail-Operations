"""Subphase 10.6 Supplier Entity Matcher scoped strictly to active store suppliers."""

import re
import uuid
from difflib import SequenceMatcher

from sqlalchemy.orm import Session

from app.ai.document_structuring.schemas import SupplierCandidateDTO, SupplierMatchResultDTO
from app.db.models.supplier import Supplier
from app.modules.ocr.enums import EntityMatchStatus
from app.modules.suppliers.repository import SupplierRepository
from app.modules.suppliers.validators import CooperationStatus

_BUSINESS_PREFIX_RE = re.compile(
    r"^(?:pt|cv|ud|toko|umkm|depot|warung|koperasi|produsen|bu|pak|ibu|bapak)\.?\s+",
    re.IGNORECASE,
)
_NON_ALNUM_RE = re.compile(r"[^a-z0-9\s]+")

_PROVISIONAL_SUPPLIER_CANDIDATE_MIN = 0.55
_PROVISIONAL_SUPPLIER_SINGLE_MIN = 0.80
_PROVISIONAL_SUPPLIER_MARGIN = 0.08


def normalize_supplier_text(raw: str) -> str:
    cleaned = _NON_ALNUM_RE.sub(" ", raw.strip().lower())
    return " ".join(cleaned.split())


def strip_business_prefixes(normalized: str) -> str:
    prev = normalized
    while True:
        nxt = _BUSINESS_PREFIX_RE.sub("", prev).strip()
        if nxt == prev:
            return nxt
        prev = nxt


class SupplierEntityMatcher:
    """Matches OCR-extracted supplier names strictly against active store Suppliers.

    Never auto-creates Supplier records and always surfaces AMBIGUOUS candidates rather than
    picking arbitrarily.
    """

    def __init__(self, suppliers: list[Supplier]) -> None:
        self._suppliers = suppliers

    @classmethod
    def from_session(cls, session: Session, *, store_id: uuid.UUID) -> "SupplierEntityMatcher":
        repo = SupplierRepository(session)
        items, _ = repo.list_suppliers(
            store_id=store_id,
            cooperation_status=CooperationStatus.ACTIVE,
            offset=0,
            limit=500,
        )
        return cls(items)

    def match(self, extracted_supplier_name: str | None) -> SupplierMatchResultDTO:
        if not extracted_supplier_name or not extracted_supplier_name.strip():
            return SupplierMatchResultDTO(
                extracted_name=None,
                status=EntityMatchStatus.NOT_APPLICABLE,
                reason="Identitas pemasok tidak tercantum pada dokumen.",
            )

        norm_query = normalize_supplier_text(extracted_supplier_name)
        stripped_query = strip_business_prefixes(norm_query)
        if not norm_query or not self._suppliers:
            return SupplierMatchResultDTO(
                extracted_name=extracted_supplier_name,
                status=EntityMatchStatus.NOT_FOUND,
                reason="Pemasok aktif tidak ditemukan pada data toko.",
            )

        # Stage 1: Exact normalized name or exact supplier_code match
        exact_hits: list[SupplierCandidateDTO] = []
        for sup in self._suppliers:
            if (
                normalize_supplier_text(sup.name) == norm_query
                or sup.supplier_code.strip().lower() == norm_query
            ):
                exact_hits.append(
                    SupplierCandidateDTO(
                        supplier_id=sup.id,
                        supplier_code=sup.supplier_code,
                        supplier_name=sup.name,
                        similarity_score=1.0,
                        matching_method="exact",
                    )
                )
        if len(exact_hits) == 1:
            hit = exact_hits[0]
            return SupplierMatchResultDTO(
                extracted_name=extracted_supplier_name,
                status=EntityMatchStatus.MATCHED,
                matched_supplier_id=hit.supplier_id,
                matched_supplier_name=hit.supplier_name,
                supplier_match_score=1.0,
                candidates=exact_hits,
                reason="Cocok persis dengan data pemasok aktif.",
            )
        if len(exact_hits) > 1:
            return SupplierMatchResultDTO(
                extracted_name=extracted_supplier_name,
                status=EntityMatchStatus.AMBIGUOUS,
                supplier_match_score=1.0,
                candidates=exact_hits[:5],
                reason="Lebih dari satu pemasok cocok; pilih pemasok secara manual.",
            )

        # Stage 2: Prefix-stripped normalized match (e.g., "CV Bakpia Jogja" vs "Bakpia Jogja")
        prefix_hits: list[SupplierCandidateDTO] = []
        for sup in self._suppliers:
            if (
                stripped_query
                and strip_business_prefixes(normalize_supplier_text(sup.name)) == stripped_query
            ):
                prefix_hits.append(
                    SupplierCandidateDTO(
                        supplier_id=sup.id,
                        supplier_code=sup.supplier_code,
                        supplier_name=sup.name,
                        similarity_score=0.95,
                        matching_method="normalized_prefix",
                    )
                )
        if len(prefix_hits) == 1:
            hit = prefix_hits[0]
            return SupplierMatchResultDTO(
                extracted_name=extracted_supplier_name,
                status=EntityMatchStatus.MATCHED,
                matched_supplier_id=hit.supplier_id,
                matched_supplier_name=hit.supplier_name,
                supplier_match_score=0.95,
                candidates=prefix_hits,
                reason="Cocok setelah normalisasi prefiks usaha.",
            )
        if len(prefix_hits) > 1:
            return SupplierMatchResultDTO(
                extracted_name=extracted_supplier_name,
                status=EntityMatchStatus.AMBIGUOUS,
                supplier_match_score=0.95,
                candidates=prefix_hits[:5],
                reason="Beberapa pemasok memiliki nama dasar serupa; mohon konfirmasi manual.",
            )

        # Stage 3: Controlled token + sequence similarity
        q_tokens = set(stripped_query.split()) if stripped_query else set(norm_query.split())
        scored: list[SupplierCandidateDTO] = []
        for sup in self._suppliers:
            sup_norm = strip_business_prefixes(normalize_supplier_text(sup.name))
            s_tokens = set(sup_norm.split())
            char_ratio = SequenceMatcher(None, stripped_query or norm_query, sup_norm).ratio()
            overlap = (
                len(q_tokens & s_tokens) / max(1, len(q_tokens | s_tokens))
                if q_tokens and s_tokens
                else 0.0
            )
            score = round((0.55 * char_ratio) + (0.45 * overlap), 4)
            if score >= _PROVISIONAL_SUPPLIER_CANDIDATE_MIN:
                scored.append(
                    SupplierCandidateDTO(
                        supplier_id=sup.id,
                        supplier_code=sup.supplier_code,
                        supplier_name=sup.name,
                        similarity_score=score,
                        matching_method="fuzzy",
                    )
                )

        if not scored:
            return SupplierMatchResultDTO(
                extracted_name=extracted_supplier_name,
                status=EntityMatchStatus.NOT_FOUND,
                reason="Pemasok tidak ditemukan pada daftar pemasok aktif toko.",
            )

        scored.sort(key=lambda c: (-c.similarity_score, c.supplier_name.lower()))
        top = scored[0]
        if (
            len(scored) > 1
            and (top.similarity_score - scored[1].similarity_score) < _PROVISIONAL_SUPPLIER_MARGIN
        ):
            return SupplierMatchResultDTO(
                extracted_name=extracted_supplier_name,
                status=EntityMatchStatus.AMBIGUOUS,
                supplier_match_score=top.similarity_score,
                candidates=scored[:5],
                reason=(
                    "Beberapa pemasok memiliki kemiripan tinggi; mohon pilih pemasok secara manual."
                ),
            )
        if top.similarity_score >= _PROVISIONAL_SUPPLIER_SINGLE_MIN:
            return SupplierMatchResultDTO(
                extracted_name=extracted_supplier_name,
                status=EntityMatchStatus.MATCHED,
                matched_supplier_id=top.supplier_id,
                matched_supplier_name=top.supplier_name,
                supplier_match_score=top.similarity_score,
                candidates=scored[:5],
                reason=(
                    "Cocok melalui pencocokan kemiripan nama pemasok (perlu konfirmasi manusia)."
                ),
            )

        return SupplierMatchResultDTO(
            extracted_name=extracted_supplier_name,
            status=EntityMatchStatus.AMBIGUOUS,
            supplier_match_score=top.similarity_score,
            candidates=scored[:5],
            reason="Kemiripan pemasok belum meyakinkan; mohon pilih atau konfirmasi manual.",
        )
