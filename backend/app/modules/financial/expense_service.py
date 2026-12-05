"""Subphase 11.2 Operational Expense Recording & Verified OCR Expense Handoff (FR-029)."""

import uuid
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Any

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.security.dependencies import (
    AuthContext,
    assert_same_store,
    assert_store_parameter_matches_scope,
)
from app.core.security.permissions import Permission
from app.db.models.financial import Expense
from app.db.models.ocr_document import OCRDocument
from app.modules.audit.service import AuditService
from app.modules.financial.consignment_rules import quantize_money
from app.modules.financial.enums import (
    ExpenseCategory,
    ExpenseStatus,
)
from app.modules.financial.exceptions import (
    DuplicateOCRFinanceRecordError,
    ExpenseNotFoundError,
    FinancialIdempotencyConflictError,
    InvalidFinancialDataError,
    InvalidFinancialStateError,
)
from app.modules.financial.repository import FinancialRepository
from app.modules.financial.schemas import (
    CreateExpenseFromOCRRequest,
    CreateExpenseRequest,
    ExpenseListResponse,
    ExpenseResponse,
    UpdateExpenseRequest,
    VoidExpenseRequest,
)
from app.modules.financial.serializers import to_expense_response
from app.modules.inventory.policy import DEFAULT_BUSINESS_TIMEZONE, get_business_today
from app.modules.ocr.enums import OCRDocumentStatus, OCRDocumentType
from app.modules.ocr.exceptions import OCRDocumentNotFoundError
from app.modules.ocr.repository import OCRRepository
from app.modules.products.validators import clean_display_text
from app.shared.exceptions.base import ForbiddenError


def _generate_expense_number(expense_date: date) -> str:
    return f"EXP-{expense_date:%Y%m%d}-{uuid.uuid4().hex[:8].upper()}"


class ExpenseService:
    """Manages store operational expenses with idempotency, audit trail & Phase 10 OCR bridge."""

    def __init__(self, session: Session) -> None:
        self._session = session
        self._repo = FinancialRepository(session)
        self._ocr_repo = OCRRepository(session)
        self._audit = AuditService(session)

    def _get_store_today(self, store_id: uuid.UUID) -> date:
        store = self._repo.get_store(store_id)
        tz = store.timezone if store is not None else DEFAULT_BUSINESS_TIMEZONE
        return get_business_today(tz)

    def _validate_expense_date(self, store_id: uuid.UUID, expense_date: date) -> None:
        today = self._get_store_today(store_id)
        if expense_date > today + timedelta(days=1):
            raise InvalidFinancialDataError(
                "Tanggal pengeluaran tidak boleh lebih dari 1 hari di masa depan."
            )

    def create_expense(
        self,
        actor: AuthContext,
        payload: CreateExpenseRequest,
    ) -> ExpenseResponse:
        """Record an operational expense with strict decimal validation and idempotency."""
        if not actor.has_permission(Permission.EXPENSES_MANAGE):
            raise ForbiddenError("Insufficient permissions to record operational expenses.")
        store_id = assert_store_parameter_matches_scope(actor, payload.store_id)
        self._validate_expense_date(store_id, payload.expense_date)

        amount = quantize_money(payload.amount)
        if amount <= Decimal("0.00"):
            raise InvalidFinancialDataError("Nominal pengeluaran harus lebih besar dari 0.")

        cleaned_desc = clean_display_text(
            payload.description,
            field_name="Description",
            max_length=500,
        )
        cleaned_vendor = (
            clean_display_text(payload.vendor_name, field_name="Vendor name", max_length=200)
            if payload.vendor_name is not None
            else None
        )
        cleaned_ref = (
            clean_display_text(
                payload.reference_number,
                field_name="Reference number",
                max_length=100,
            )
            if payload.reference_number is not None
            else None
        )
        cleaned_notes = (
            clean_display_text(payload.notes, field_name="Notes", max_length=500)
            if payload.notes is not None
            else None
        )

        cleaned_idem: str | None = None
        if payload.idempotency_key is not None:
            cleaned_idem = payload.idempotency_key.strip()
            if not cleaned_idem:
                raise InvalidFinancialDataError("idempotency_key cannot be blank whitespace.")
            existing = self._repo.get_expense_by_idempotency_key(store_id, cleaned_idem)
            if existing is not None:
                if (
                    existing.expense_date != payload.expense_date
                    or existing.category != payload.category.value
                    or existing.amount != amount
                    or existing.description != cleaned_desc
                ):
                    raise FinancialIdempotencyConflictError(
                        "idempotency_key sudah digunakan untuk catatan pengeluaran berbeda."
                    )
                return to_expense_response(existing)

        expense = Expense(
            store_id=store_id,
            expense_number=_generate_expense_number(payload.expense_date),
            expense_date=payload.expense_date,
            category=payload.category.value,
            description=cleaned_desc,
            vendor_name=cleaned_vendor,
            amount=amount,
            currency="IDR",
            payment_method=payload.payment_method.value,
            reference_number=cleaned_ref,
            status=ExpenseStatus.RECORDED.value,
            idempotency_key=cleaned_idem,
            notes=cleaned_notes,
            created_by=actor.user_id,
            updated_by=actor.user_id,
        )
        self._session.add(expense)
        try:
            self._session.flush()
            self._audit.record_event(
                store_id=store_id,
                actor_id=actor.user_id,
                action="expense.created",
                entity_type="expense",
                entity_id=expense.id,
                metadata={
                    "expense_number": expense.expense_number,
                    "expense_date": expense.expense_date.isoformat(),
                    "category": expense.category,
                    "amount": str(expense.amount),
                    "payment_method": expense.payment_method,
                },
            )
            self._session.commit()
        except IntegrityError as exc:
            self._session.rollback()
            self._audit.discard_pending_events()
            if cleaned_idem is not None:
                existing = self._repo.get_expense_by_idempotency_key(store_id, cleaned_idem)
                if existing is not None:
                    return to_expense_response(existing)
            raise FinancialIdempotencyConflictError(
                "Catatan pengeluaran dengan referensi atau idempotency key ini sudah ada."
            ) from exc
        except Exception:
            self._session.rollback()
            self._audit.discard_pending_events()
            raise

        self._audit.emit_committed_events()
        return to_expense_response(expense)

    def create_expense_from_ocr(
        self,
        actor: AuthContext,
        ocr_document_id: uuid.UUID,
        payload: CreateExpenseFromOCRRequest,
    ) -> ExpenseResponse:
        """Convert an APPROVED Phase 10 EXPENSE_RECEIPT OCR document into an official Expense.

        Strictly blocks unapproved, rejected, or non-expense OCR documents (PRD §16.6 & FR-022).
        """
        if not actor.has_permission(Permission.EXPENSES_MANAGE):
            raise ForbiddenError("Insufficient permissions to record expenses from OCR documents.")

        document: OCRDocument | None = self._ocr_repo.get_document_by_id(
            ocr_document_id,
            for_update=True,
        )
        if document is None:
            raise OCRDocumentNotFoundError("OCR document was not found.")
        assert_same_store(actor, document.store_id)

        if document.processing_status != OCRDocumentStatus.APPROVED.value:
            raise InvalidFinancialStateError(
                "Dokumen OCR yang belum disetujui tidak boleh masuk ke catatan pengeluaran resmi."
            )
        if document.document_type != OCRDocumentType.EXPENSE_RECEIPT.value:
            raise InvalidFinancialDataError(
                "Hanya dokumen OCR bertipe 'expense_receipt' yang dapat dicatat sebagai "
                "pengeluaran operasional."
            )

        existing_ocr_expense = self._repo.get_expense_by_ocr_document_id(document.id)
        if existing_ocr_expense is not None:
            raise DuplicateOCRFinanceRecordError(
                "Dokumen OCR ini sudah pernah dicatat menjadi pengeluaran operasional resmi."
            )

        extraction = self._ocr_repo.get_active_or_latest_extraction(
            document, include_children=False
        )
        if extraction is None or not extraction.verified_data_json:
            raise InvalidFinancialStateError(
                "Dokumen OCR tidak memiliki snapshot data terverifikasi (verified_data_json)."
            )

        verified = extraction.verified_data_json
        raw_total = verified.get("grand_total") or verified.get("computed_items_sum")
        if raw_total is None:
            raise InvalidFinancialDataError(
                "Dokumen OCR terverifikasi tidak memiliki nominal total pengeluaran yang valid."
            )
        amount = quantize_money(Decimal(str(raw_total)))
        if amount <= Decimal("0.00"):
            raise InvalidFinancialDataError("Nominal pengeluaran dari dokumen OCR harus > 0.")

        if payload.expense_date_override is not None:
            expense_date = payload.expense_date_override
        elif verified.get("transaction_date"):
            expense_date = date.fromisoformat(str(verified["transaction_date"]))
        else:
            expense_date = self._get_store_today(document.store_id)
        self._validate_expense_date(document.store_id, expense_date)

        vendor_name = verified.get("supplier_name")
        ref_num = verified.get("document_number")
        description = (
            clean_display_text(payload.description, field_name="Description", max_length=500)
            if payload.description is not None
            else clean_display_text(
                f"Pengeluaran dari nota OCR {ref_num or document.original_filename}",
                field_name="Description",
                max_length=500,
            )
        )
        cleaned_notes = (
            clean_display_text(payload.notes, field_name="Notes", max_length=500)
            if payload.notes is not None
            else f"Dicatat dari dokumen OCR terverifikasi {document.id}"
        )

        cleaned_idem = payload.idempotency_key.strip() if payload.idempotency_key else None
        if cleaned_idem:
            existing_idem = self._repo.get_expense_by_idempotency_key(
                document.store_id,
                cleaned_idem,
            )
            if existing_idem is not None:
                if existing_idem.ocr_document_id != document.id:
                    raise FinancialIdempotencyConflictError(
                        "idempotency_key sudah digunakan untuk pengeluaran berbeda."
                    )
                return to_expense_response(existing_idem)

        now = datetime.now(UTC)
        expense = Expense(
            store_id=document.store_id,
            expense_number=_generate_expense_number(expense_date),
            expense_date=expense_date,
            category=payload.category.value,
            description=description,
            vendor_name=str(vendor_name)[:200] if vendor_name else None,
            amount=amount,
            currency="IDR",
            payment_method=payload.payment_method.value,
            reference_number=str(ref_num)[:100] if ref_num else None,
            ocr_document_id=document.id,
            status=ExpenseStatus.RECORDED.value,
            idempotency_key=cleaned_idem,
            notes=cleaned_notes,
            created_by=actor.user_id,
            updated_by=actor.user_id,
        )
        self._session.add(expense)
        try:
            self._session.flush()
            document.downstream_reference_type = "expense"
            document.downstream_reference_id = str(expense.id)
            document.downstream_posted_at = now

            self._audit.record_event(
                store_id=document.store_id,
                actor_id=actor.user_id,
                action="expense.created_from_ocr",
                entity_type="expense",
                entity_id=expense.id,
                metadata={
                    "expense_number": expense.expense_number,
                    "ocr_document_id": str(document.id),
                    "amount": str(expense.amount),
                    "category": expense.category,
                },
            )
            self._session.commit()
        except IntegrityError as exc:
            self._session.rollback()
            self._audit.discard_pending_events()
            raise DuplicateOCRFinanceRecordError(
                "Dokumen OCR ini sudah pernah dicatat menjadi pengeluaran operasional."
            ) from exc
        except Exception:
            self._session.rollback()
            self._audit.discard_pending_events()
            raise

        self._audit.emit_committed_events()
        return to_expense_response(expense)

    def update_expense(
        self,
        actor: AuthContext,
        expense_id: uuid.UUID,
        payload: UpdateExpenseRequest,
    ) -> ExpenseResponse:
        """Update a recorded expense with full before/after audit diff."""
        if not actor.has_permission(Permission.EXPENSES_MANAGE):
            raise ForbiddenError("Insufficient permissions to update operational expenses.")
        expense = self._repo.get_expense_by_id(expense_id, for_update=True)
        if expense is None:
            raise ExpenseNotFoundError("Operational expense was not found.")
        assert_same_store(actor, expense.store_id)

        if expense.status != ExpenseStatus.RECORDED.value:
            raise InvalidFinancialStateError("Voided expenses cannot be modified.")

        changes: dict[str, Any] = {}
        fields_set = payload.model_fields_set

        if "expense_date" in fields_set and payload.expense_date is not None:
            self._validate_expense_date(expense.store_id, payload.expense_date)
            if payload.expense_date != expense.expense_date:
                changes["expense_date"] = {
                    "old": expense.expense_date.isoformat(),
                    "new": payload.expense_date.isoformat(),
                }
                expense.expense_date = payload.expense_date

        if (
            "category" in fields_set
            and payload.category is not None
            and payload.category.value != expense.category
        ):
            changes["category"] = {"old": expense.category, "new": payload.category.value}
            expense.category = payload.category.value

        if "description" in fields_set and payload.description is not None:
            cleaned = clean_display_text(
                payload.description,
                field_name="Description",
                max_length=500,
            )
            if cleaned != expense.description:
                changes["description"] = {"old": expense.description, "new": cleaned}
                expense.description = cleaned

        if "amount" in fields_set and payload.amount is not None:
            quant = quantize_money(payload.amount)
            if quant <= Decimal("0.00"):
                raise InvalidFinancialDataError("Nominal pengeluaran harus > 0.")
            if quant != expense.amount:
                changes["amount"] = {"old": str(expense.amount), "new": str(quant)}
                expense.amount = quant

        if (
            "payment_method" in fields_set
            and payload.payment_method is not None
            and payload.payment_method.value != expense.payment_method
        ):
            changes["payment_method"] = {
                "old": expense.payment_method,
                "new": payload.payment_method.value,
            }
            expense.payment_method = payload.payment_method.value

        if "vendor_name" in fields_set:
            new_v = (
                clean_display_text(payload.vendor_name, field_name="Vendor name", max_length=200)
                if payload.vendor_name is not None
                else None
            )
            if new_v != expense.vendor_name:
                changes["vendor_name"] = {"old": expense.vendor_name, "new": new_v}
                expense.vendor_name = new_v

        if "reference_number" in fields_set:
            new_ref = (
                clean_display_text(
                    payload.reference_number,
                    field_name="Reference number",
                    max_length=100,
                )
                if payload.reference_number is not None
                else None
            )
            if new_ref != expense.reference_number:
                changes["reference_number"] = {"old": expense.reference_number, "new": new_ref}
                expense.reference_number = new_ref

        if "notes" in fields_set:
            new_notes = (
                clean_display_text(payload.notes, field_name="Notes", max_length=500)
                if payload.notes is not None
                else None
            )
            if new_notes != expense.notes:
                changes["notes"] = {"old": expense.notes, "new": new_notes}
                expense.notes = new_notes

        if not changes:
            raise InvalidFinancialDataError("No expense changes were provided.")

        expense.updated_by = actor.user_id
        self._audit.record_event(
            store_id=expense.store_id,
            actor_id=actor.user_id,
            action="expense.updated",
            entity_type="expense",
            entity_id=expense.id,
            metadata={"changes": changes, "reason": payload.change_reason},
        )
        try:
            self._session.commit()
        except Exception:
            self._session.rollback()
            self._audit.discard_pending_events()
            raise
        self._audit.emit_committed_events()
        return to_expense_response(expense)

    def void_expense(
        self,
        actor: AuthContext,
        expense_id: uuid.UUID,
        payload: VoidExpenseRequest,
    ) -> ExpenseResponse:
        """Void a recorded operational expense cleanly without deleting history."""
        if not actor.has_permission(Permission.EXPENSES_MANAGE):
            raise ForbiddenError("Insufficient permissions to void operational expenses.")
        expense = self._repo.get_expense_by_id(expense_id, for_update=True)
        if expense is None:
            raise ExpenseNotFoundError("Operational expense was not found.")
        assert_same_store(actor, expense.store_id)

        if expense.status == ExpenseStatus.VOIDED.value:
            raise InvalidFinancialStateError("Expense has already been voided.")

        cleaned_reason = clean_display_text(
            payload.reason, field_name="Void reason", max_length=500
        )
        expense.status = ExpenseStatus.VOIDED.value
        expense.voided_by = actor.user_id
        expense.voided_at = datetime.now(UTC)
        expense.void_reason = cleaned_reason
        expense.updated_by = actor.user_id

        self._audit.record_event(
            store_id=expense.store_id,
            actor_id=actor.user_id,
            action="expense.voided",
            entity_type="expense",
            entity_id=expense.id,
            metadata={"amount": str(expense.amount), "reason": cleaned_reason},
        )
        try:
            self._session.commit()
        except Exception:
            self._session.rollback()
            self._audit.discard_pending_events()
            raise
        self._audit.emit_committed_events()
        return to_expense_response(expense)

    def get_expense(self, actor: AuthContext, expense_id: uuid.UUID) -> ExpenseResponse:
        if not (
            actor.has_permission(Permission.EXPENSES_MANAGE)
            or actor.has_permission(Permission.REPORTS_READ)
        ):
            raise ForbiddenError("Insufficient permissions to view operational expenses.")
        expense = self._repo.get_expense_by_id(expense_id)
        if expense is None:
            raise ExpenseNotFoundError("Operational expense was not found.")
        assert_same_store(actor, expense.store_id)
        return to_expense_response(expense)

    def list_expenses(
        self,
        actor: AuthContext,
        *,
        period_start: date | None = None,
        period_end: date | None = None,
        category: ExpenseCategory | None = None,
        status: ExpenseStatus | None = None,
        offset: int = 0,
        limit: int = 50,
        store_id: uuid.UUID | None = None,
    ) -> ExpenseListResponse:
        if not (
            actor.has_permission(Permission.EXPENSES_MANAGE)
            or actor.has_permission(Permission.REPORTS_READ)
        ):
            raise ForbiddenError("Insufficient permissions to list operational expenses.")
        scoped_store_id = assert_store_parameter_matches_scope(actor, store_id)
        if period_start is not None and period_end is not None and period_end < period_start:
            raise InvalidFinancialDataError("period_end cannot precede period_start.")

        items, total = self._repo.list_expenses(
            store_id=scoped_store_id,
            period_start=period_start,
            period_end=period_end,
            category=category,
            status=status,
            offset=offset,
            limit=limit,
        )
        recorded_sum = sum(
            (e.amount for e in items if e.status == ExpenseStatus.RECORDED.value),
            Decimal("0.00"),
        )
        return ExpenseListResponse(
            items=[to_expense_response(e) for e in items],
            total=total,
            total_recorded_amount=quantize_money(recorded_sum),
            offset=offset,
            limit=limit,
        )
