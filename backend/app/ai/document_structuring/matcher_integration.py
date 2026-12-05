"""Subphase 10.6 Master Data Matcher integrating Phase 4 ProductMatcher & Phase 5 Suppliers."""

import uuid

from sqlalchemy.orm import Session

from app.ai.document_structuring.schemas import ProductCandidateDTO, StructuredReceiptResult
from app.ai.document_structuring.supplier_matcher import SupplierEntityMatcher
from app.ai.product_matching import MatchStatus, ProductMatcher
from app.modules.ocr.enums import EntityMatchStatus, FieldValidationStatus


class ReceiptMasterDataMatcher:
    """Enriches a StructuredReceiptResult with store-scoped Product & Supplier matching.

    Strictly read-only: NEVER creates new Products or Suppliers automatically.
    Keeps product_match_score & supplier_match_score strictly distinct from OCR confidence.
    """

    def __init__(
        self,
        *,
        product_matcher: ProductMatcher,
        supplier_matcher: SupplierEntityMatcher,
    ) -> None:
        self._product_matcher = product_matcher
        self._supplier_matcher = supplier_matcher

    @classmethod
    def from_session(cls, session: Session, *, store_id: uuid.UUID) -> "ReceiptMasterDataMatcher":
        return cls(
            product_matcher=ProductMatcher.from_session(session, store_id=store_id),
            supplier_matcher=SupplierEntityMatcher.from_session(session, store_id=store_id),
        )

    def enrich(self, structured: StructuredReceiptResult) -> StructuredReceiptResult:
        """Attach Product & Supplier matching results and surface ambiguity review reasons."""
        # 1. Supplier matching
        sup_match = self._supplier_matcher.match(structured.supplier_name)
        structured.supplier_match = sup_match
        if sup_match.status in {EntityMatchStatus.AMBIGUOUS, EntityMatchStatus.NOT_FOUND}:
            structured.needs_review_reasons.append(
                f"Pemasok '{structured.supplier_name}' berstatus {sup_match.status.value}; "
                "mohon konfirmasi atau pilih pemasok manual."
            )

        # 2. Product matching per extracted line item via existing Phase 7 ProductMatcher
        for item in structured.items:
            if not item.product_name:
                item.product_match_status = EntityMatchStatus.NOT_FOUND
                item.product_match_score = None
                continue

            pm = self._product_matcher.match_mention(item.product_name)
            item.product_match_candidates = [
                ProductCandidateDTO(
                    product_id=c.product_id,
                    product_name=c.product_name,
                    category=c.category,
                    unit=c.unit,
                    matched_term=c.matched_term,
                    matching_method=c.matching_method.value,
                    similarity_score=c.similarity_score,
                )
                for c in pm.candidates
            ]
            item.product_match_score = pm.matching_score

            if pm.status == MatchStatus.MATCHED and pm.matched_product_id is not None:
                item.matched_product_id = pm.matched_product_id
                item.product_match_status = EntityMatchStatus.MATCHED
            elif pm.status == MatchStatus.AMBIGUOUS:
                item.matched_product_id = None
                item.product_match_status = EntityMatchStatus.AMBIGUOUS
                if item.validation_status == FieldValidationStatus.VALID:
                    item.validation_status = FieldValidationStatus.AMBIGUOUS
                    item.validation_note = pm.reason
                structured.needs_review_reasons.append(
                    f"Produk baris #{item.line_number} ('{item.product_name}') ambigu; "
                    "pilih produk katalog yang tepat."
                )
            else:
                item.matched_product_id = None
                item.product_match_status = EntityMatchStatus.NOT_FOUND
                if item.validation_status == FieldValidationStatus.VALID:
                    item.validation_status = FieldValidationStatus.AMBIGUOUS
                    item.validation_note = pm.reason
                structured.needs_review_reasons.append(
                    f"Produk baris #{item.line_number} ('{item.product_name}') tidak ditemukan "
                    "di katalog aktif."
                )

        structured.needs_review_reasons = list(dict.fromkeys(structured.needs_review_reasons))
        return structured
