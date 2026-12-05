"""Subphases 11.5 & 11.6 Report Preparation, Approval, Post-Approval Revisions & Settlements.

Enforces PRD FR-028, FR-030, FR-031, FR-032 & §16.4:
- Report approval strictly restricted to ``Permission.REPORTS_APPROVE`` (``store_owner`` only).
- Approved reports are immutable in place; post-approval changes create an auditable new version
  that supersedes the prior report while preserving full historical snapshots.
- Supplier settlement finalization strictly requires an ``approved`` parent FinancialReport and
  fully resolved consignment agreement terms (no automatic bank transfers).
- Suppliers can view ONLY their own approved-report settlement statements (zero cross-supplier
  or store-internal profit/expense exposure).
"""

import uuid
from datetime import UTC, date, datetime

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.security.dependencies import (
    AuthContext,
    assert_same_store,
    assert_store_parameter_matches_scope,
    assert_supplier_ownership,
)
from app.core.security.permissions import Permission, UserRole
from app.db.models.financial import (
    FinancialReport,
    FinancialReportRevision,
    SupplierSettlementLine,
    SupplierSettlementStatement,
)
from app.modules.audit.service import AuditService
from app.modules.financial.calculation_engine import (
    FinancialCalculationEngine,
    FinancialCalculationResult,
)
from app.modules.financial.enums import (
    FinancialReportStatus,
    FinancialReportType,
    SettlementStatus,
)
from app.modules.financial.exceptions import (
    FinancialIdempotencyConflictError,
    FinancialReportNotFoundError,
    InvalidFinancialDataError,
    InvalidFinancialStateError,
    ReportImmutableError,
    SettlementRequiresApprovedReportError,
    SettlementStatementNotFoundError,
)
from app.modules.financial.repository import FinancialRepository
from app.modules.financial.schemas import (
    ApproveFinancialReportRequest,
    DisputeSettlementRequest,
    FinancialReportDetailResponse,
    FinancialReportHistoryResponse,
    FinancialReportListResponse,
    PrepareFinancialReportRequest,
    RecordSettlementRequest,
    ReviseApprovedReportRequest,
    SalesSummaryResponse,
    SubmitReportForApprovalRequest,
    SupplierSettlementListResponse,
    SupplierSettlementResponse,
)
from app.modules.financial.serializers import (
    to_report_detail_response,
    to_report_summary_response,
    to_revision_response,
    to_settlement_response,
)
from app.modules.products.validators import clean_display_text
from app.shared.exceptions.base import ForbiddenError


def _generate_report_number(period_end: date) -> str:
    return f"FIN-{period_end:%Y%m%d}-{uuid.uuid4().hex[:8].upper()}"


def _generate_statement_number(period_end: date) -> str:
    return f"STL-{period_end:%Y%m%d}-{uuid.uuid4().hex[:8].upper()}"


class FinancialReportService:
    """Orchestrates report lifecycle, immutable snapshots, approvals, revisions & settlements."""

    def __init__(self, session: Session) -> None:
        self._session = session
        self._repo = FinancialRepository(session)
        self._engine = FinancialCalculationEngine(session)
        self._audit = AuditService(session)

    @staticmethod
    def _apply_calculation_to_report(
        report: FinancialReport,
        calc: FinancialCalculationResult,
    ) -> list[SupplierSettlementStatement]:
        report.timezone = calc.timezone
        report.currency = calc.currency
        report.verified_transaction_count = calc.verified_transaction_count
        report.excluded_unverified_transaction_count = calc.excluded_unverified_transaction_count
        report.total_units_sold = calc.total_units_sold
        report.gross_sales = calc.gross_sales
        report.discount_total = calc.discount_total
        report.returns_adjustment_total = calc.returns_adjustment_total
        report.net_sales = calc.net_sales
        report.cash_payments_received = calc.cash_payments_received
        report.digital_payments_received = calc.digital_payments_received
        report.total_payments_received = calc.total_payments_received
        report.store_owned_net_sales = calc.store_owned_net_sales
        report.consignment_net_sales = calc.consignment_net_sales
        report.store_owned_cogs = calc.store_owned_cogs
        report.supplier_entitlement_total = calc.supplier_entitlement_total
        report.store_consignment_commission = calc.store_consignment_commission
        report.gross_profit = calc.gross_profit
        report.total_operating_expenses = calc.total_operating_expenses
        report.estimated_net_profit = calc.estimated_net_profit
        report.cogs_completeness_status = calc.cogs_completeness_status.value
        report.missing_cost_units_count = calc.missing_cost_units_count
        report.has_unresolved_issues = calc.has_unresolved_issues
        report.data_quality_warnings_json = [w.model_dump(mode="json") for w in calc.warnings]
        report.report_snapshot_json = calc.snapshot

        statements: list[SupplierSettlementStatement] = []
        for comp in calc.supplier_settlements:
            st = SupplierSettlementStatement(
                store_id=calc.store_id,
                financial_report_id=report.id,
                supplier_id=comp.supplier_id,
                statement_number=_generate_statement_number(calc.period_end),
                period_start=calc.period_start,
                period_end=calc.period_end,
                currency=calc.currency,
                status=SettlementStatus.DRAFT.value,
                consignment_units_sold=comp.consignment_units_sold,
                consignment_units_returned=comp.consignment_units_returned,
                consignment_units_damaged=comp.consignment_units_damaged,
                gross_consignment_sales=comp.gross_consignment_sales,
                discount_adjustment=comp.discount_adjustment,
                return_damage_adjustment=comp.return_damage_adjustment,
                net_consignment_sales=comp.net_consignment_sales,
                supplier_entitlement_amount=comp.supplier_entitlement_amount,
                store_commission_amount=comp.store_commission_amount,
                has_unresolved_terms=comp.has_unresolved_terms,
                unresolved_issues_json=list(comp.unresolved_issues),
                agreement_snapshots_json=list(comp.agreement_snapshots.values()),
            )
            st.lines = [
                SupplierSettlementLine(
                    store_id=calc.store_id,
                    sale_id=line.sale_id,
                    sale_item_id=line.sale_item_id,
                    stock_movement_id=line.stock_movement_id,
                    batch_id=line.batch_id,
                    product_id=line.product_id,
                    agreement_id=line.agreement_id,
                    agreement_version=line.agreement_version,
                    line_type=line.line_type.value,
                    product_name_snapshot=line.product_name_snapshot,
                    quantity=line.quantity,
                    unit_sale_price=line.unit_sale_price,
                    gross_amount=line.gross_amount,
                    net_amount=line.net_amount,
                    sharing_scheme=line.sharing_scheme,
                    supplier_rate_pct=line.supplier_rate_pct,
                    store_rate_pct=line.store_rate_pct,
                    supplier_share_amount=line.supplier_share_amount,
                    store_commission_amount=line.store_commission_amount,
                    note=line.note,
                )
                for line in comp.lines
            ]
            statements.append(st)
        return statements

    # ---- FR-028 Live Sales Summary ----

    def get_sales_summary(
        self,
        actor: AuthContext,
        *,
        period_start: date,
        period_end: date,
        store_id: uuid.UUID | None = None,
    ) -> SalesSummaryResponse:
        if not actor.has_permission(Permission.REPORTS_READ):
            raise ForbiddenError("Insufficient permissions to read financial sales summaries.")
        scoped_store_id = assert_store_parameter_matches_scope(actor, store_id)
        return self._engine.build_sales_summary(
            store_id=scoped_store_id,
            period_start=period_start,
            period_end=period_end,
        )

    # ---- FR-028/030/031/032 Report Lifecycle ----

    def prepare_report(
        self,
        actor: AuthContext,
        payload: PrepareFinancialReportRequest,
    ) -> FinancialReportDetailResponse:
        """Prepare a traceable draft operational financial report & supplier statements."""
        if not actor.has_permission(Permission.REPORTS_READ):
            raise ForbiddenError("Insufficient permissions to prepare financial reports.")
        scoped_store_id = assert_store_parameter_matches_scope(actor, payload.store_id)

        if payload.report_type == FinancialReportType.DAILY and (
            payload.period_start != payload.period_end
        ):
            raise InvalidFinancialDataError(
                "Laporan tipe 'daily' harus memiliki period_start yang sama dengan period_end."
            )

        cleaned_idem: str | None = None
        if payload.idempotency_key is not None:
            cleaned_idem = payload.idempotency_key.strip()
            if not cleaned_idem:
                raise InvalidFinancialDataError("idempotency_key cannot be blank whitespace.")
            existing = self._repo.get_report_by_idempotency_key(scoped_store_id, cleaned_idem)
            if existing is not None:
                if (
                    existing.report_type != payload.report_type.value
                    or existing.period_start != payload.period_start
                    or existing.period_end != payload.period_end
                ):
                    raise FinancialIdempotencyConflictError(
                        "idempotency_key sudah digunakan untuk periode laporan berbeda."
                    )
                loaded = self._repo.get_report_by_id(existing.id, include_children=True)
                assert loaded is not None
                return to_report_detail_response(loaded)

        calc = self._engine.compute(
            store_id=scoped_store_id,
            period_start=payload.period_start,
            period_end=payload.period_end,
        )

        now = datetime.now(UTC)
        report = FinancialReport(
            store_id=scoped_store_id,
            report_number=_generate_report_number(payload.period_end),
            report_type=payload.report_type.value,
            period_start=payload.period_start,
            period_end=payload.period_end,
            status=FinancialReportStatus.DRAFT.value,
            version=1,
            idempotency_key=cleaned_idem,
            prepared_by=actor.user_id,
            prepared_at=now,
        )
        self._session.add(report)
        self._session.flush()

        statements = self._apply_calculation_to_report(report, calc)
        for st in statements:
            self._session.add(st)

        self._session.add(
            FinancialReportRevision(
                store_id=scoped_store_id,
                financial_report_id=report.id,
                action="report_prepared",
                previous_status=None,
                new_status=report.status,
                changed_data_json={
                    "report_type": report.report_type,
                    "period_start": report.period_start.isoformat(),
                    "period_end": report.period_end.isoformat(),
                    "net_sales": str(report.net_sales),
                    "estimated_net_profit": str(report.estimated_net_profit),
                    "supplier_statement_count": len(statements),
                },
                actor_id=actor.user_id,
            )
        )
        self._audit.record_event(
            store_id=scoped_store_id,
            actor_id=actor.user_id,
            action="financial_report.prepared",
            entity_type="financial_report",
            entity_id=report.id,
            metadata={
                "report_number": report.report_number,
                "report_type": report.report_type,
                "period_start": report.period_start.isoformat(),
                "period_end": report.period_end.isoformat(),
                "has_unresolved_issues": report.has_unresolved_issues,
            },
        )
        try:
            self._session.commit()
        except IntegrityError as exc:
            self._session.rollback()
            self._audit.discard_pending_events()
            if cleaned_idem is not None:
                existing = self._repo.get_report_by_idempotency_key(scoped_store_id, cleaned_idem)
                if existing is not None:
                    loaded = self._repo.get_report_by_id(existing.id, include_children=True)
                    assert loaded is not None
                    return to_report_detail_response(loaded)
            raise FinancialIdempotencyConflictError(
                "Gagal membuat laporan keuangan karena konflik idempotensi atau nomor laporan."
            ) from exc
        except Exception:
            self._session.rollback()
            self._audit.discard_pending_events()
            raise
        self._audit.emit_committed_events()

        loaded = self._repo.get_report_by_id(report.id, include_children=True)
        assert loaded is not None
        return to_report_detail_response(loaded)

    def refresh_draft_report(
        self,
        actor: AuthContext,
        report_id: uuid.UUID,
    ) -> FinancialReportDetailResponse:
        """Recalculate an unapproved draft/pending report; strictly blocks approved reports."""
        if not actor.has_permission(Permission.REPORTS_READ):
            raise ForbiddenError("Insufficient permissions to refresh draft financial reports.")
        report = self._repo.get_report_by_id(report_id, include_children=True, for_update=True)
        if report is None:
            raise FinancialReportNotFoundError("Financial report was not found.")
        assert_same_store(actor, report.store_id)

        current_status = FinancialReportStatus(report.status)
        if current_status in {FinancialReportStatus.APPROVED, FinancialReportStatus.SUPERSEDED}:
            raise ReportImmutableError(
                "Laporan yang sudah disetujui atau digantikan tidak dapat ditimpa langsung; "
                "gunakan proses revisi ber-audit."
            )

        previous_snapshot = {
            "net_sales": str(report.net_sales),
            "total_operating_expenses": str(report.total_operating_expenses),
            "estimated_net_profit": str(report.estimated_net_profit),
            "supplier_entitlement_total": str(report.supplier_entitlement_total),
        }

        calc = self._engine.compute(
            store_id=report.store_id,
            period_start=report.period_start,
            period_end=report.period_end,
        )

        # Replace draft settlement statements cleanly inside the transaction
        for old_st in list(report.settlement_statements):
            self._session.delete(old_st)
        self._session.flush()

        new_statements = self._apply_calculation_to_report(report, calc)
        for st in new_statements:
            self._session.add(st)
        report.prepared_at = datetime.now(UTC)

        self._session.add(
            FinancialReportRevision(
                store_id=report.store_id,
                financial_report_id=report.id,
                action="report_refreshed",
                previous_status=current_status.value,
                new_status=report.status,
                changed_data_json={
                    "before": previous_snapshot,
                    "after": {
                        "net_sales": str(report.net_sales),
                        "total_operating_expenses": str(report.total_operating_expenses),
                        "estimated_net_profit": str(report.estimated_net_profit),
                        "supplier_entitlement_total": str(report.supplier_entitlement_total),
                    },
                },
                actor_id=actor.user_id,
            )
        )
        self._audit.record_event(
            store_id=report.store_id,
            actor_id=actor.user_id,
            action="financial_report.refreshed",
            entity_type="financial_report",
            entity_id=report.id,
            metadata={"report_number": report.report_number},
        )
        try:
            self._session.commit()
        except Exception:
            self._session.rollback()
            self._audit.discard_pending_events()
            raise
        self._audit.emit_committed_events()

        loaded = self._repo.get_report_by_id(report.id, include_children=True)
        assert loaded is not None
        return to_report_detail_response(loaded)

    def submit_for_approval(
        self,
        actor: AuthContext,
        report_id: uuid.UUID,
        payload: SubmitReportForApprovalRequest,
    ) -> FinancialReportDetailResponse:
        """Transition a draft financial report into ``pending_approval``."""
        if not actor.has_permission(Permission.REPORTS_READ):
            raise ForbiddenError("Insufficient permissions to submit financial reports.")
        report = self._repo.get_report_by_id(report_id, include_children=True, for_update=True)
        if report is None:
            raise FinancialReportNotFoundError("Financial report was not found.")
        assert_same_store(actor, report.store_id)

        if report.status != FinancialReportStatus.DRAFT.value:
            raise InvalidFinancialStateError(
                f"Laporan berstatus '{report.status}' tidak dapat diajukan persetujuan."
            )

        cleaned_note = (
            clean_display_text(payload.note, field_name="Note", max_length=500)
            if payload.note is not None
            else None
        )
        report.status = FinancialReportStatus.PENDING_APPROVAL.value
        self._session.add(
            FinancialReportRevision(
                store_id=report.store_id,
                financial_report_id=report.id,
                action="report_submitted_for_approval",
                previous_status=FinancialReportStatus.DRAFT.value,
                new_status=report.status,
                reason=cleaned_note,
                actor_id=actor.user_id,
            )
        )
        self._audit.record_event(
            store_id=report.store_id,
            actor_id=actor.user_id,
            actor_role=actor.role.value,
            action="financial_report.submitted",
            entity_type="financial_report",
            entity_id=report.id,
            previous_value={"status": FinancialReportStatus.DRAFT.value},
            new_value={"status": report.status, "report_number": report.report_number},
            metadata={"report_number": report.report_number},
        )
        try:
            self._session.commit()
        except Exception:
            self._session.rollback()
            self._audit.discard_pending_events()
            raise
        self._audit.emit_committed_events()
        self._sync_reconciliation_alerts(report.store_id)

        loaded = self._repo.get_report_by_id(report.id, include_children=True)
        assert loaded is not None
        return to_report_detail_response(loaded)

    def approve_report(
        self,
        actor: AuthContext,
        report_id: uuid.UUID,
        payload: ApproveFinancialReportRequest,
    ) -> FinancialReportDetailResponse:
        """Explicitly approve a financial report (STORE_OWNER / Permission.REPORTS_APPROVE only)."""
        if not actor.has_permission(Permission.REPORTS_APPROVE):
            raise ForbiddenError(
                "Hanya pemilik toko (store_owner) dengan izin reports:approve yang dapat "
                "menyetujui laporan keuangan."
            )
        report = self._repo.get_report_by_id(report_id, include_children=True, for_update=True)
        if report is None:
            raise FinancialReportNotFoundError("Financial report was not found.")
        assert_same_store(actor, report.store_id)

        current_status = FinancialReportStatus(report.status)
        if current_status == FinancialReportStatus.APPROVED:
            raise InvalidFinancialStateError("Laporan keuangan ini sudah disetujui.")
        if current_status == FinancialReportStatus.SUPERSEDED:
            raise ReportImmutableError("Laporan yang sudah digantikan tidak dapat disetujui.")

        if report.has_unresolved_issues and not payload.acknowledge_unresolved_warnings:
            raise InvalidFinancialStateError(
                "Laporan memiliki peringatan/catatan belum terselesaikan (misalnya unit_cost "
                "belum lengkap atau ketentuan konsinyasi belum jelas). Tinjau terlebih dahulu "
                "atau aktifkan acknowledge_unresolved_warnings secara eksplisit."
            )

        existing_approved = self._repo.get_approved_report_for_period(
            store_id=report.store_id,
            report_type=FinancialReportType(report.report_type),
            period_start=report.period_start,
            period_end=report.period_end,
        )
        if existing_approved is not None and existing_approved.id != report.id:
            raise InvalidFinancialStateError(
                f"Sudah ada laporan terverifikasi aktif ({existing_approved.report_number}) "
                "untuk periode ini. Gunakan endpoint revisi pada laporan tersebut."
            )

        now = datetime.now(UTC)
        cleaned_note = (
            clean_display_text(payload.approval_note, field_name="Approval note", max_length=500)
            if payload.approval_note is not None
            else None
        )
        report.status = FinancialReportStatus.APPROVED.value
        report.approved_by = actor.user_id
        report.approved_at = now
        report.approval_note = cleaned_note

        # Only statements with resolved consignment terms become ready_for_settlement
        ready_count = 0
        blocked_count = 0
        for st in report.settlement_statements:
            if not st.has_unresolved_terms:
                st.status = SettlementStatus.READY_FOR_SETTLEMENT.value
                ready_count += 1
            else:
                blocked_count += 1

        self._session.add(
            FinancialReportRevision(
                store_id=report.store_id,
                financial_report_id=report.id,
                action="report_approved",
                previous_status=current_status.value,
                new_status=report.status,
                changed_data_json={
                    "approved_at": now.isoformat(),
                    "acknowledge_unresolved_warnings": payload.acknowledge_unresolved_warnings,
                    "ready_settlement_statements": ready_count,
                    "unresolved_settlement_statements": blocked_count,
                },
                reason=cleaned_note,
                actor_id=actor.user_id,
            )
        )
        self._audit.record_event(
            store_id=report.store_id,
            actor_id=actor.user_id,
            actor_role=actor.role.value,
            action="financial_report.approved",
            entity_type="financial_report",
            entity_id=report.id,
            previous_value={"status": current_status.value},
            new_value={
                "status": report.status,
                "report_number": report.report_number,
                "version": report.version,
                "net_sales": str(report.net_sales),
                "estimated_net_profit": str(report.estimated_net_profit),
                "supplier_entitlement_total": str(report.supplier_entitlement_total),
            },
            metadata={
                "report_number": report.report_number,
                "version": report.version,
                "net_sales": str(report.net_sales),
                "estimated_net_profit": str(report.estimated_net_profit),
                "supplier_entitlement_total": str(report.supplier_entitlement_total),
            },
        )
        try:
            self._session.commit()
        except IntegrityError as exc:
            self._session.rollback()
            self._audit.discard_pending_events()
            raise InvalidFinancialStateError(
                "Sudah terdapat laporan disetujui aktif untuk periode ini."
            ) from exc
        except Exception:
            self._session.rollback()
            self._audit.discard_pending_events()
            raise
        self._audit.emit_committed_events()
        self._sync_reconciliation_alerts(report.store_id)

        loaded = self._repo.get_report_by_id(report.id, include_children=True)
        assert loaded is not None
        return to_report_detail_response(loaded)

    def revise_approved_report(
        self,
        actor: AuthContext,
        report_id: uuid.UUID,
        payload: ReviseApprovedReportRequest,
    ) -> FinancialReportDetailResponse:
        """Create an auditable post-approval revision superseding an approved report.

        Preserves the historical approved report snapshot intact and links version N -> N+1.
        """
        if not actor.has_permission(Permission.REPORTS_APPROVE):
            raise ForbiddenError(
                "Hanya pemilik toko dengan izin reports:approve yang dapat merevisi laporan "
                "yang telah disetujui."
            )
        old_report = self._repo.get_report_by_id(report_id, include_children=True, for_update=True)
        if old_report is None:
            raise FinancialReportNotFoundError("Financial report was not found.")
        assert_same_store(actor, old_report.store_id)

        if old_report.status != FinancialReportStatus.APPROVED.value:
            raise InvalidFinancialStateError(
                "Revisi pasca-persetujuan hanya berlaku untuk laporan berstatus 'approved'."
            )

        cleaned_reason = clean_display_text(
            payload.reason,
            field_name="Revision reason",
            max_length=500,
        )
        calc = self._engine.compute(
            store_id=old_report.store_id,
            period_start=old_report.period_start,
            period_end=old_report.period_end,
        )

        # Detect if any prior supplier statements were already marked settled before revision!
        already_settled_ids = [
            str(st.id)
            for st in old_report.settlement_statements
            if st.status == SettlementStatus.SETTLED.value
        ]
        if already_settled_ids:
            calc.has_unresolved_issues = True
            from app.modules.financial.schemas import DataQualityWarning

            calc.warnings.append(
                DataQualityWarning(
                    code="PRIOR_STATEMENT_ALREADY_SETTLED",
                    severity="blocking",
                    message=(
                        f"{len(already_settled_ids)} pernyataan bagi hasil pada versi "
                        f"sebelumnya ({old_report.report_number}) telah berstatus 'settled'; "
                        "lakukan rekonsiliasi selisih pembayaran pemasok secara teliti."
                    ),
                    reference_type="financial_report",
                    reference_id=str(old_report.id),
                )
            )

        now = datetime.now(UTC)
        new_report = FinancialReport(
            store_id=old_report.store_id,
            report_number=_generate_report_number(old_report.period_end),
            report_type=old_report.report_type,
            period_start=old_report.period_start,
            period_end=old_report.period_end,
            status=FinancialReportStatus.DRAFT.value,
            version=old_report.version + 1,
            parent_report_id=old_report.id,
            revision_reason=cleaned_reason,
            prepared_by=actor.user_id,
            prepared_at=now,
        )
        self._session.add(new_report)
        self._session.flush()

        new_statements = self._apply_calculation_to_report(new_report, calc)
        for st in new_statements:
            self._session.add(st)

        # Transition prior approved report -> superseded (keeping all prior numeric columns intact!)
        old_report.status = FinancialReportStatus.SUPERSEDED.value
        old_report.superseded_by_report_id = new_report.id
        old_report.superseded_at = now
        for old_st in old_report.settlement_statements:
            if old_st.status != SettlementStatus.SETTLED.value:
                old_st.status = SettlementStatus.SUPERSEDED.value

        self._session.add(
            FinancialReportRevision(
                store_id=old_report.store_id,
                financial_report_id=old_report.id,
                action="report_superseded_by_revision",
                previous_status=FinancialReportStatus.APPROVED.value,
                new_status=FinancialReportStatus.SUPERSEDED.value,
                changed_data_json={
                    "superseded_by_report_id": str(new_report.id),
                    "superseded_by_report_number": new_report.report_number,
                    "new_version": new_report.version,
                },
                reason=cleaned_reason,
                actor_id=actor.user_id,
            )
        )
        self._session.add(
            FinancialReportRevision(
                store_id=new_report.store_id,
                financial_report_id=new_report.id,
                action="report_revision_created",
                previous_status=None,
                new_status=new_report.status,
                changed_data_json={
                    "parent_report_id": str(old_report.id),
                    "parent_report_number": old_report.report_number,
                    "previous_version": old_report.version,
                    "new_version": new_report.version,
                    "prior_settled_statement_ids": already_settled_ids,
                },
                reason=cleaned_reason,
                actor_id=actor.user_id,
            )
        )
        self._audit.record_event(
            store_id=new_report.store_id,
            actor_id=actor.user_id,
            actor_role=actor.role.value,
            action="financial_report.revised",
            entity_type="financial_report",
            entity_id=new_report.id,
            previous_value={
                "parent_report_id": str(old_report.id),
                "version": old_report.version,
                "status": FinancialReportStatus.APPROVED.value,
            },
            new_value={
                "version": new_report.version,
                "status": new_report.status,
                "reason": cleaned_reason,
            },
            metadata={
                "parent_report_id": str(old_report.id),
                "new_version": new_report.version,
                "reason": cleaned_reason,
            },
        )
        try:
            self._session.commit()
        except Exception:
            self._session.rollback()
            self._audit.discard_pending_events()
            raise
        self._audit.emit_committed_events()
        self._sync_reconciliation_alerts(new_report.store_id)

        loaded = self._repo.get_report_by_id(new_report.id, include_children=True)
        assert loaded is not None
        return to_report_detail_response(loaded)

    def get_report(
        self,
        actor: AuthContext,
        report_id: uuid.UUID,
    ) -> FinancialReportDetailResponse:
        if not actor.has_permission(Permission.REPORTS_READ):
            raise ForbiddenError("Insufficient permissions to view financial reports.")
        report = self._repo.get_report_by_id(report_id, include_children=True)
        if report is None:
            raise FinancialReportNotFoundError("Financial report was not found.")
        assert_same_store(actor, report.store_id)
        return to_report_detail_response(report)

    def list_reports(
        self,
        actor: AuthContext,
        *,
        report_type: FinancialReportType | None = None,
        status: FinancialReportStatus | None = None,
        period_start: date | None = None,
        period_end: date | None = None,
        offset: int = 0,
        limit: int = 50,
        store_id: uuid.UUID | None = None,
    ) -> FinancialReportListResponse:
        if not actor.has_permission(Permission.REPORTS_READ):
            raise ForbiddenError("Insufficient permissions to list financial reports.")
        scoped_store_id = assert_store_parameter_matches_scope(actor, store_id)
        items, total = self._repo.list_reports(
            store_id=scoped_store_id,
            report_type=report_type,
            status=status,
            period_start=period_start,
            period_end=period_end,
            offset=offset,
            limit=limit,
        )
        return FinancialReportListResponse(
            items=[to_report_summary_response(r) for r in items],
            total=total,
            offset=offset,
            limit=limit,
        )

    def get_report_history(
        self,
        actor: AuthContext,
        report_id: uuid.UUID,
    ) -> FinancialReportHistoryResponse:
        if not actor.has_permission(Permission.REPORTS_READ):
            raise ForbiddenError("Insufficient permissions to view report audit history.")
        report = self._repo.get_report_by_id(report_id)
        if report is None:
            raise FinancialReportNotFoundError("Financial report was not found.")
        assert_same_store(actor, report.store_id)
        revisions = self._repo.list_revisions_for_report(report.id)
        return FinancialReportHistoryResponse(
            report_id=report.id,
            report_number=report.report_number,
            status=FinancialReportStatus(report.status),
            version=report.version,
            revisions=[to_revision_response(r) for r in revisions],
        )

    # ---- FR-031 Supplier Settlement Reconciliation & Supplier Transparency ----

    def list_settlements(
        self,
        actor: AuthContext,
        *,
        supplier_id: uuid.UUID | None = None,
        financial_report_id: uuid.UUID | None = None,
        status: SettlementStatus | None = None,
        offset: int = 0,
        limit: int = 50,
        store_id: uuid.UUID | None = None,
    ) -> SupplierSettlementListResponse:
        """List supplier settlement statements scoped to store or linked supplier (FR-031/018)."""
        if actor.role == UserRole.SUPPLIER:
            if actor.supplier_id is None or actor.store_id is None:
                raise ForbiddenError("Supplier account is not linked to a valid supplier profile.")
            if supplier_id is not None and supplier_id != actor.supplier_id:
                raise ForbiddenError("Suppliers cannot inspect other suppliers' settlement data.")
            items, total = self._repo.list_settlements(
                store_id=actor.store_id,
                supplier_id=actor.supplier_id,
                financial_report_id=financial_report_id,
                status=status,
                approved_reports_only=True,
                offset=offset,
                limit=limit,
            )
            return SupplierSettlementListResponse(
                items=[to_settlement_response(st, include_lines=False) for st in items],
                total=total,
                offset=offset,
                limit=limit,
            )

        if not actor.has_permission(Permission.REPORTS_READ):
            raise ForbiddenError("Insufficient permissions to view supplier settlements.")
        scoped_store_id = assert_store_parameter_matches_scope(actor, store_id)
        items, total = self._repo.list_settlements(
            store_id=scoped_store_id,
            supplier_id=supplier_id,
            financial_report_id=financial_report_id,
            status=status,
            approved_reports_only=False,
            offset=offset,
            limit=limit,
        )
        return SupplierSettlementListResponse(
            items=[to_settlement_response(st, include_lines=False) for st in items],
            total=total,
            offset=offset,
            limit=limit,
        )

    def get_settlement(
        self,
        actor: AuthContext,
        statement_id: uuid.UUID,
    ) -> SupplierSettlementResponse:
        """Inspect a single supplier settlement statement with line-level provenance."""
        statement = self._repo.get_settlement_by_id(statement_id, include_lines=True)
        if statement is None:
            raise SettlementStatementNotFoundError("Supplier settlement statement was not found.")

        if actor.role == UserRole.SUPPLIER:
            assert_supplier_ownership(actor, resource_supplier_id=statement.supplier_id)
            if (
                statement.financial_report is None
                or statement.financial_report.status != FinancialReportStatus.APPROVED.value
            ):
                raise ForbiddenError(
                    "Pemasok hanya dapat melihat laporan bagi hasil dari laporan keuangan "
                    "yang telah disetujui."
                )
            return to_settlement_response(statement, include_lines=True)

        if not actor.has_permission(Permission.REPORTS_READ):
            raise ForbiddenError("Insufficient permissions to view supplier settlement details.")
        assert_same_store(actor, statement.store_id)
        return to_settlement_response(statement, include_lines=True)

    def record_settlement(
        self,
        actor: AuthContext,
        statement_id: uuid.UUID,
        payload: RecordSettlementRequest,
    ) -> SupplierSettlementResponse:
        """Record completion of manual supplier settlement ONLY after report approval (FR-031)."""
        if not actor.has_permission(Permission.REPORTS_APPROVE):
            raise ForbiddenError(
                "Hanya pemilik toko dengan izin reports:approve yang dapat mencatat penyelesaian "
                "hak bagi hasil pemasok."
            )
        statement = self._repo.get_settlement_by_id(
            statement_id,
            include_lines=True,
            for_update=True,
        )
        if statement is None:
            raise SettlementStatementNotFoundError("Supplier settlement statement was not found.")
        assert_same_store(actor, statement.store_id)

        # PRD §16.4 Rule 7: Supplier settlement MUST NEVER be finalized from an unapproved report!
        if (
            statement.financial_report is None
            or statement.financial_report.status != FinancialReportStatus.APPROVED.value
        ):
            raise SettlementRequiresApprovedReportError(
                "Penyelesaian hak bagi hasil pemasok tidak boleh dilakukan berdasarkan laporan "
                "keuangan yang belum disetujui (atau sudah digantikan)."
            )

        if statement.has_unresolved_terms:
            raise InvalidFinancialStateError(
                "Pernyataan bagi hasil ini memiliki ketentuan konsinyasi yang belum terselesaikan "
                "dan tidak dapat diselesaikan sebelum perjanjian diperbaiki dan laporan direvisi."
            )

        if statement.status == SettlementStatus.SETTLED.value:
            raise InvalidFinancialStateError(
                "Pernyataan bagi hasil pemasok ini sudah tercatat selesai (settled)."
            )
        if statement.status != SettlementStatus.READY_FOR_SETTLEMENT.value:
            raise InvalidFinancialStateError(
                f"Pernyataan berstatus '{statement.status}' tidak dapat diselesaikan."
            )

        cleaned_ref = (
            clean_display_text(
                payload.settlement_reference,
                field_name="Settlement reference",
                max_length=128,
            )
            if payload.settlement_reference is not None
            else None
        )
        cleaned_note = (
            clean_display_text(
                payload.settlement_note, field_name="Settlement note", max_length=500
            )
            if payload.settlement_note is not None
            else None
        )

        now = datetime.now(UTC)
        prev_status = statement.status
        statement.status = SettlementStatus.SETTLED.value
        statement.settled_by = actor.user_id
        statement.settled_at = now
        statement.settlement_method = payload.settlement_method.value
        statement.settlement_reference = cleaned_ref
        statement.settlement_note = cleaned_note

        self._session.add(
            FinancialReportRevision(
                store_id=statement.store_id,
                financial_report_id=statement.financial_report_id,
                action="supplier_settlement_recorded",
                previous_status=prev_status,
                new_status=statement.status,
                changed_data_json={
                    "statement_id": str(statement.id),
                    "statement_number": statement.statement_number,
                    "supplier_id": str(statement.supplier_id),
                    "supplier_entitlement_amount": str(statement.supplier_entitlement_amount),
                    "settlement_method": statement.settlement_method,
                    "settlement_reference": statement.settlement_reference,
                },
                reason=cleaned_note,
                actor_id=actor.user_id,
            )
        )
        self._audit.record_event(
            store_id=statement.store_id,
            actor_id=actor.user_id,
            actor_role=actor.role.value,
            action="supplier_settlement.settled",
            entity_type="supplier_settlement_statement",
            entity_id=statement.id,
            previous_value={"status": prev_status},
            new_value={
                "status": statement.status,
                "supplier_id": str(statement.supplier_id),
                "amount": str(statement.supplier_entitlement_amount),
                "settlement_method": statement.settlement_method,
            },
            metadata={
                "statement_number": statement.statement_number,
                "supplier_id": str(statement.supplier_id),
                "amount": str(statement.supplier_entitlement_amount),
                "settlement_method": statement.settlement_method,
            },
        )
        try:
            self._session.commit()
        except Exception:
            self._session.rollback()
            self._audit.discard_pending_events()
            raise
        self._audit.emit_committed_events()
        self._sync_reconciliation_alerts(statement.store_id)

        reloaded = self._repo.get_settlement_by_id(statement.id, include_lines=True)
        assert reloaded is not None
        return to_settlement_response(reloaded, include_lines=True)

    def dispute_settlement(
        self,
        actor: AuthContext,
        statement_id: uuid.UUID,
        payload: DisputeSettlementRequest,
    ) -> SupplierSettlementResponse:
        """Flag a supplier settlement statement as disputed for reconciliation review."""
        if not actor.has_permission(Permission.REPORTS_APPROVE):
            raise ForbiddenError("Insufficient permissions to dispute supplier settlements.")
        statement = self._repo.get_settlement_by_id(
            statement_id,
            include_lines=True,
            for_update=True,
        )
        if statement is None:
            raise SettlementStatementNotFoundError("Supplier settlement statement was not found.")
        assert_same_store(actor, statement.store_id)

        if statement.status in {SettlementStatus.SETTLED.value, SettlementStatus.SUPERSEDED.value}:
            raise InvalidFinancialStateError(
                f"Pernyataan berstatus '{statement.status}' tidak dapat ditandai sengketa."
            )

        cleaned_reason = clean_display_text(payload.reason, field_name="Reason", max_length=500)
        prev_status = statement.status
        statement.status = SettlementStatus.DISPUTED.value
        statement.settlement_note = cleaned_reason

        self._session.add(
            FinancialReportRevision(
                store_id=statement.store_id,
                financial_report_id=statement.financial_report_id,
                action="supplier_settlement_disputed",
                previous_status=prev_status,
                new_status=statement.status,
                changed_data_json={"statement_id": str(statement.id)},
                reason=cleaned_reason,
                actor_id=actor.user_id,
            )
        )
        self._audit.record_event(
            store_id=statement.store_id,
            actor_id=actor.user_id,
            actor_role=actor.role.value,
            action="supplier_settlement.disputed",
            entity_type="supplier_settlement_statement",
            entity_id=statement.id,
            previous_value={"status": prev_status},
            new_value={"status": statement.status, "reason": cleaned_reason},
            metadata={"statement_number": statement.statement_number, "reason": cleaned_reason},
        )
        try:
            self._session.commit()
        except Exception:
            self._session.rollback()
            self._audit.discard_pending_events()
            raise
        self._audit.emit_committed_events()
        self._sync_reconciliation_alerts(statement.store_id)

        reloaded = self._repo.get_settlement_by_id(statement.id, include_lines=True)
        assert reloaded is not None
        return to_settlement_response(reloaded, include_lines=True)

    def _sync_reconciliation_alerts(self, store_id: uuid.UUID) -> None:
        """Idempotently synchronize FR-036 supplier reconciliation & approval alerts."""
        from app.modules.notifications.alert_engine import OperationalAlertEngine

        engine = OperationalAlertEngine(self._session)
        engine.evaluate_reconciliation_alerts(store_id)
        self._session.commit()
