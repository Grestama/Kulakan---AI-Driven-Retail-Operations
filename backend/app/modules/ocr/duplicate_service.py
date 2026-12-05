"""FR-023 (P1) Duplicate Document Detection with transparent evidence & human confirmation.

Design guarantees:
- Detects exact binary re-uploads via SHA-256 checksum AND logical duplicates via invoice number,
  supplier, transaction date, grand total, and item-signature overlap.
- Never flags supplier + date alone as a duplicate (prevents false positives when a supplier
  delivers twice on the same day).
- Never auto-deletes suspected duplicate documents; always flags warnings for human confirmation.
- Preserves prior human review decisions (confirmed_duplicate / confirmed_distinct) across rescans.
"""

import re
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy.orm import Session

from app.core.security.dependencies import AuthContext, assert_same_store
from app.core.security.permissions import Permission
from app.db.models.ocr_document import (
    OCRDocument,
    OCRDuplicateMatch,
    OCRExtraction,
    OCRRevisionHistory,
)
from app.modules.audit.service import AuditService
from app.modules.ocr.enums import (
    DuplicateDocumentStatus,
    DuplicateMatchReviewStatus,
)
from app.modules.ocr.exceptions import OCRDocumentNotFoundError
from app.modules.ocr.repository import OCRRepository
from app.modules.ocr.schemas import (
    OCRDuplicateListResponse,
    OCRDuplicateMatchResponse,
    ReviewDuplicateMatchRequest,
)
from app.modules.ocr.serializers import (
    effective_header_values,
    line_effective_product_name,
    line_effective_quantity,
    to_duplicate_match_response,
)
from app.modules.products.validators import clean_display_text
from app.shared.exceptions.base import ForbiddenError

_ALNUM_PATTERN = re.compile(r"[^a-z0-9]+")


def _normalize_token(text: str | None) -> str | None:
    if not text:
        return None
    normalized = _ALNUM_PATTERN.sub("", text.strip().lower())
    return normalized if len(normalized) >= 3 else None


def _item_signatures(extraction: OCRExtraction) -> set[str]:
    sigs: set[str] = set()
    for item in extraction.line_items:
        if item.is_deleted_by_user:
            continue
        qty = line_effective_quantity(item)
        if item.matched_product_id is not None:
            key = f"pid:{item.matched_product_id}:{qty}"
        else:
            norm_name = _normalize_token(line_effective_product_name(item))
            if norm_name is None:
                continue
            key = f"name:{norm_name}:{qty}"
        sigs.add(key)
    return sigs


class DuplicateDocumentDetector:
    """Evaluates exact binary and multi-signal logical duplicate receipt candidates (FR-023)."""

    def __init__(self, session: Session) -> None:
        self._session = session
        self._repo = OCRRepository(session)
        self._audit = AuditService(session)

    def _upsert_match_in_tx(
        self,
        *,
        document: OCRDocument,
        matched_document_id: uuid.UUID,
        similarity_score: Decimal,
        reasons: list[str],
        evidence: dict[str, Any],
    ) -> OCRDuplicateMatch:
        existing = self._repo.get_duplicate_match_by_pair(document.id, matched_document_id)
        if existing is not None:
            existing.similarity_score = max(existing.similarity_score, similarity_score)
            merged_reasons = list(dict.fromkeys([*(existing.match_reasons_json or []), *reasons]))
            existing.match_reasons_json = merged_reasons
            existing.evidence_json = {**(existing.evidence_json or {}), **evidence}
            # Preserve prior human review decisions and flush so subsequent reads see merged data.
            self._session.flush()
            return existing

        match = OCRDuplicateMatch(
            store_id=document.store_id,
            document_id=document.id,
            matched_document_id=matched_document_id,
            similarity_score=similarity_score,
            match_reasons_json=reasons,
            evidence_json=evidence,
            review_status=DuplicateMatchReviewStatus.SUSPECTED.value,
        )
        self._session.add(match)
        self._session.flush()
        return match

    def _sync_document_duplicate_status_in_tx(self, document: OCRDocument) -> None:
        self._session.flush()
        matches = self._repo.list_duplicate_matches_for_document(document.id)
        if not matches:
            document.duplicate_status = DuplicateDocumentStatus.NONE.value
            return
        statuses = {m.review_status for m in matches}
        if DuplicateMatchReviewStatus.CONFIRMED_DUPLICATE.value in statuses:
            document.duplicate_status = DuplicateDocumentStatus.CONFIRMED_DUPLICATE.value
        elif DuplicateMatchReviewStatus.SUSPECTED.value in statuses:
            document.duplicate_status = DuplicateDocumentStatus.SUSPECTED.value
        else:
            document.duplicate_status = DuplicateDocumentStatus.CONFIRMED_DISTINCT.value

    def scan_exact_checksum_in_tx(self, document: OCRDocument) -> list[OCRDuplicateMatch]:
        """Flag any other store document with an identical binary SHA-256 checksum."""
        same_hash_docs = self._repo.find_documents_by_checksum(
            document.store_id,
            document.sha256_checksum,
            exclude_document_id=document.id,
        )
        recorded: list[OCRDuplicateMatch] = []
        for other in same_hash_docs:
            recorded.append(
                self._upsert_match_in_tx(
                    document=document,
                    matched_document_id=other.id,
                    similarity_score=Decimal("1.0000"),
                    reasons=["exact_file_sha256"],
                    evidence={
                        "sha256_checksum": document.sha256_checksum,
                        "matched_filename": other.original_filename,
                    },
                )
            )
        self._sync_document_duplicate_status_in_tx(document)
        return recorded

    def scan_after_extraction_in_tx(
        self,
        document: OCRDocument,
        extraction: OCRExtraction,
    ) -> list[OCRDuplicateMatch]:
        """Run exact checksum + logical multi-signal duplicate scan within an active TX."""
        recorded = list(self.scan_exact_checksum_in_tx(document))

        doc_num, tx_date, supplier_name, grand_total = effective_header_values(extraction)
        norm_doc_num = _normalize_token(doc_num)
        norm_supplier = _normalize_token(supplier_name)
        item_sigs = _item_signatures(extraction)

        candidates = self._repo.find_candidate_extractions_for_duplicate_check(
            store_id=document.store_id,
            exclude_document_id=document.id,
            document_number=doc_num,
            transaction_date=tx_date,
            matched_supplier_id=extraction.matched_supplier_id,
        )

        for cand in candidates:
            c_doc_num, c_tx_date, c_supplier_name, c_grand_total = effective_header_values(cand)
            c_norm_doc_num = _normalize_token(c_doc_num)
            c_norm_supplier = _normalize_token(c_supplier_name)

            score = Decimal("0.0000")
            reasons: list[str] = []
            evidence: dict[str, Any] = {}

            invoice_matched = (
                norm_doc_num is not None
                and c_norm_doc_num is not None
                and len(norm_doc_num) >= 4
                and norm_doc_num == c_norm_doc_num
            )
            if invoice_matched:
                score += Decimal("0.5000")
                reasons.append("invoice_number_match")
                evidence["document_number"] = doc_num

            supplier_matched = False
            if (
                extraction.matched_supplier_id is not None
                and cand.matched_supplier_id is not None
                and extraction.matched_supplier_id == cand.matched_supplier_id
            ):
                supplier_matched = True
            elif norm_supplier is not None and c_norm_supplier is not None:
                supplier_matched = norm_supplier == c_norm_supplier
            if supplier_matched:
                score += Decimal("0.2000")
                reasons.append("same_supplier")
                evidence["supplier_name"] = supplier_name

            date_matched = tx_date is not None and c_tx_date is not None and tx_date == c_tx_date
            if date_matched:
                score += Decimal("0.1500")
                reasons.append("same_transaction_date")
                evidence["transaction_date"] = tx_date.isoformat()

            total_matched = (
                grand_total is not None
                and c_grand_total is not None
                and grand_total > Decimal("0.00")
                and grand_total == c_grand_total
            )
            if total_matched:
                score += Decimal("0.2500")
                reasons.append("same_grand_total")
                evidence["grand_total"] = str(grand_total)

            cand_sigs = _item_signatures(cand)
            if item_sigs and cand_sigs:
                union = item_sigs | cand_sigs
                jaccard = len(item_sigs & cand_sigs) / len(union)
                if jaccard >= 0.50:
                    score += Decimal("0.2000")
                    reasons.append("similar_line_items")
                    evidence["item_overlap_jaccard"] = round(jaccard, 4)

            capped_score = min(score, Decimal("1.0000"))

            # Anti-false-positive policy:
            # Supplier + Date alone (0.35) MUST NOT trigger a suspected duplicate warning.
            is_suspected = invoice_matched or capped_score >= Decimal("0.6000")
            if is_suspected:
                recorded.append(
                    self._upsert_match_in_tx(
                        document=document,
                        matched_document_id=cand.document_id,
                        similarity_score=capped_score,
                        reasons=reasons,
                        evidence=evidence,
                    )
                )

        self._sync_document_duplicate_status_in_tx(document)
        return recorded

    def list_duplicates(
        self,
        actor: AuthContext,
        document_id: uuid.UUID,
    ) -> OCRDuplicateListResponse:
        if not actor.has_permission(Permission.OCR_PROCESS):
            raise ForbiddenError("Insufficient permissions to view OCR duplicate matches.")
        document = self._repo.get_document_by_id(document_id)
        if document is None:
            raise OCRDocumentNotFoundError("OCR document was not found.")
        assert_same_store(actor, document.store_id)
        matches = self._repo.list_duplicate_matches_for_document(document.id)
        return OCRDuplicateListResponse(
            document_id=document.id,
            duplicate_status=DuplicateDocumentStatus(document.duplicate_status),
            matches=[to_duplicate_match_response(m) for m in matches],
        )

    def review_duplicate_match(
        self,
        actor: AuthContext,
        document_id: uuid.UUID,
        match_id: uuid.UUID,
        payload: ReviewDuplicateMatchRequest,
    ) -> OCRDuplicateMatchResponse:
        """Record human confirmation resolving a suspected duplicate warning."""
        if not actor.has_permission(Permission.OCR_PROCESS):
            raise ForbiddenError("Insufficient permissions to review OCR duplicate warnings.")
        document = self._repo.get_document_by_id(document_id, for_update=True)
        if document is None:
            raise OCRDocumentNotFoundError("OCR document was not found.")
        assert_same_store(actor, document.store_id)

        match = self._repo.get_duplicate_match_by_id(match_id)
        if match is None or match.document_id != document.id:
            raise OCRDocumentNotFoundError(
                "Duplicate match record was not found for this document."
            )

        previous_decision = match.review_status
        previous_doc_dup_status = document.duplicate_status
        cleaned_note = (
            clean_display_text(payload.note, field_name="Review note", max_length=500)
            if payload.note is not None
            else None
        )

        match.review_status = payload.decision.value
        match.reviewed_by = actor.user_id
        match.reviewed_at = datetime.now(UTC)
        match.review_note = cleaned_note

        self._sync_document_duplicate_status_in_tx(document)

        revision = OCRRevisionHistory(
            store_id=document.store_id,
            document_id=document.id,
            extraction_id=document.active_extraction_id,
            action="duplicate_match_reviewed",
            previous_status=previous_doc_dup_status,
            new_status=document.duplicate_status,
            changed_fields_json={
                "match_id": str(match.id),
                "matched_document_id": str(match.matched_document_id),
                "previous_decision": previous_decision,
                "new_decision": match.review_status,
            },
            reason=cleaned_note,
            actor_id=actor.user_id,
        )
        self._session.add(revision)
        self._audit.record_event(
            store_id=document.store_id,
            actor_id=actor.user_id,
            action="ocr_document.duplicate_reviewed",
            entity_type="ocr_document",
            entity_id=document.id,
            metadata={
                "match_id": str(match.id),
                "matched_document_id": str(match.matched_document_id),
                "decision": match.review_status,
                "document_duplicate_status": document.duplicate_status,
            },
        )
        try:
            self._session.commit()
        except Exception:
            self._session.rollback()
            self._audit.discard_pending_events()
            raise
        self._audit.emit_committed_events()

        reloaded = self._repo.get_duplicate_match_by_id(match.id)
        assert reloaded is not None
        # Ensure matched_document is populated for serializer
        _ = reloaded.matched_document
        return to_duplicate_match_response(reloaded)
