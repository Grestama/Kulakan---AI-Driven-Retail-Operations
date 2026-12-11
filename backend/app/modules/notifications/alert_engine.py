"""Idempotent Expiry, Critical Stock & Supplier Reconciliation Alert Engines (FR-035, FR-036).

Strict architectural guarantees:
- NEVER modifies inventory batch quantities, batch statuses, sales, payments, or financial reports.
- NEVER fabricates expiry dates for batches with ``expiry_date IS NULL``.
- NEVER invents default critical stock numbers: products without a configured product or store
  threshold are skipped cleanly and counted as unconfigured.
- NEVER recalculates consignment profit sharing: inspects actual Phase 11 ``FinancialReport`` and
  ``SupplierSettlementStatement`` statuses directly.
- Fully idempotent across repeated and concurrent executions via database-backed deduplication keys.
"""

import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.security.dependencies import AuthContext, assert_store_parameter_matches_scope
from app.core.security.permissions import Permission, UserRole
from app.db.models.financial import FinancialReport, SupplierSettlementStatement
from app.db.models.notification import Notification
from app.db.models.store import Store
from app.db.models.user import User
from app.modules.dashboard.repository import DashboardRepository
from app.modules.financial.enums import FinancialReportStatus, SettlementStatus
from app.modules.inventory.policy import (
    DEFAULT_BUSINESS_TIMEZONE,
    classify_expiry_state,
    get_business_today,
)
from app.modules.inventory.repository import InventoryRepository
from app.modules.notifications.enums import NotificationSeverity, NotificationType
from app.modules.notifications.repository import NotificationRepository
from app.modules.notifications.schemas import AlertEvaluationResultResponse
from app.modules.notifications.service import NotificationService, parse_store_preferences
from app.shared.exceptions.base import ForbiddenError, NotFoundError


@dataclass
class _EngineSweepStats:
    created: int = 0
    deduplicated: int = 0
    resolved: int = 0
    active: int = 0
    unconfigured_products: int = 0


class OperationalAlertEngine:
    """Evaluates expiry, critical stock, and supplier reconciliation alert conditions safely."""

    def __init__(self, session: Session) -> None:
        self._session = session
        self._notif_service = NotificationService(session)
        self._notif_repo = NotificationRepository(session)
        self._inv_repo = InventoryRepository(session)
        self._dash_repo = DashboardRepository(session)

    # ---- 1. Expiry Alerts (FR-025 + FR-035) ----

    def evaluate_expiry_alerts(
        self,
        store_id: uuid.UUID,
        *,
        as_of_date: date | None = None,
        store: Store | None = None,
        store_managers: list[User] | None = None,
        preloaded_active_rows: list[Notification] | None = None,
        supplier_user_cache: dict[uuid.UUID, User | None] | None = None,
    ) -> _EngineSweepStats:
        """Detect near-expiry and expired batches with stock; auto-resolve cleared alerts."""
        stats = _EngineSweepStats()
        resolved_store = store if store is not None else self._notif_repo.get_store_by_id(store_id)
        if resolved_store is None:
            return stats

        prefs = parse_store_preferences(resolved_store.notification_preferences_json)
        if not (prefs.in_app_enabled and prefs.expiry_alerts_enabled):
            return stats

        tz_name = resolved_store.timezone or DEFAULT_BUSINESS_TIMEZONE
        reference_date = as_of_date or get_business_today(tz_name)
        threshold_days = resolved_store.expiry_warning_days

        recipients = (
            store_managers
            if store_managers is not None
            else self._notif_repo.list_active_store_users_by_roles(
                store_id=store_id,
                roles=(UserRole.STORE_OWNER, UserRole.STORE_ADMIN),
            )
        )
        near_batches = self._inv_repo.list_near_expiry_batches(
            store_id=store_id,
            reference_date=reference_date,
            threshold_days=threshold_days,
            include_zero_stock=False,
        )
        expired_batches = self._inv_repo.list_expired_batches(
            store_id=store_id,
            reference_date=reference_date,
            include_zero_stock=False,
        )

        active_rows = (
            preloaded_active_rows
            if preloaded_active_rows is not None
            else self._notif_repo.list_active_for_store_types(
                store_id=store_id,
                notification_types=(NotificationType.EXPIRY_WARNING,),
            )
        )
        existing_active_map: dict[tuple[uuid.UUID, str], Notification] = {
            (r.recipient_user_id, r.deduplication_key): r for r in active_rows
        }

        sup_cache = supplier_user_cache if supplier_user_cache is not None else {}
        missing_supplier_ids = list(
            dict.fromkeys(
                batch.supplier_id
                for batch in (*near_batches, *expired_batches)
                if batch.expiry_date is not None
                and batch.source_type == "consignment"
                and batch.supplier_id is not None
                and batch.supplier_id not in sup_cache
            )
        )
        if missing_supplier_ids:
            loaded_suppliers = self._notif_repo.list_active_supplier_users_by_ids(
                missing_supplier_ids
            )
            for sup_id in missing_supplier_ids:
                sup_cache[sup_id] = loaded_suppliers.get(sup_id)

        active_pairs: set[tuple[uuid.UUID, str]] = set()

        # Near-expiry (including expiring_today)
        for batch in near_batches:
            if batch.expiry_date is None:
                continue
            expiry_state, days_left = classify_expiry_state(
                expiry_date=batch.expiry_date,
                expiration_status=batch.expiration_status,
                reference_date=reference_date,
                threshold_days=threshold_days,
            )
            severity = (
                NotificationSeverity.CRITICAL
                if expiry_state == "expiring_today"
                else NotificationSeverity.WARNING
            )
            exp_source = getattr(batch, "expiry_source", None) or "none"
            exp_confirmed = bool(getattr(batch, "expiry_confirmed", False))
            is_estimated = exp_source == "default_shelf_life_estimated" and not exp_confirmed
            expiry_provenance = "estimated" if is_estimated else "confirmed"

            dedup_key = f"expiry:near:{batch.id}:{batch.expiry_date.isoformat()}"
            prefix = "[Perkiraan] " if is_estimated else ""
            title = (
                f"{prefix}Batch Kedaluwarsa Hari Ini: {batch.product_name_snapshot}"
                if expiry_state == "expiring_today"
                else f"{prefix}Mendekati Kedaluwarsa: {batch.product_name_snapshot}"
            )
            provenance_note = (
                " (perkiraan masa simpan — belum dikonfirmasi sebagai tanggal faktual kemasan)"
                if is_estimated
                else " (tanggal kedaluwarsa terverifikasi)"
            )
            message = (
                f"Batch {batch.batch_code} ({batch.product_name_snapshot}) tersisa "
                f"{batch.remaining_quantity} {batch.unit_snapshot} dengan tanggal kedaluwarsa "
                f"{batch.expiry_date.isoformat()} ({days_left} hari tersisa){provenance_note}."
            )
            meta = {
                "alert_subtype": expiry_state,
                "expiry_provenance": expiry_provenance,
                "expiry_source": exp_source,
                "expiry_confirmed": exp_confirmed,
                "batch_id": str(batch.id),
                "batch_code": batch.batch_code,
                "product_id": str(batch.product_id),
                "product_name": batch.product_name_snapshot,
                "remaining_quantity": batch.remaining_quantity,
                "expiry_date": batch.expiry_date.isoformat(),
                "days_until_expiry": days_left,
                "threshold_days": threshold_days,
                "trace_endpoint": f"/api/v1/traceability/batches/{batch.id}",
            }

            target_users = list(recipients)
            if batch.source_type == "consignment" and batch.supplier_id is not None:
                sup_user = sup_cache.get(batch.supplier_id)
                if sup_user is not None:
                    target_users.append(sup_user)

            for user in target_users:
                active_pairs.add((user.id, dedup_key))
                _, created = self._notif_service.create_or_keep_alert(
                    store_id=store_id,
                    recipient_user_id=user.id,
                    recipient_role=user.role,
                    notification_type=NotificationType.EXPIRY_WARNING,
                    severity=severity,
                    title=title,
                    message=message,
                    deduplication_key=dedup_key,
                    related_entity_type="inventory_batch",
                    related_entity_id=batch.id,
                    metadata=meta,
                    existing_active_map=existing_active_map,
                )
                stats.active += 1
                if created:
                    stats.created += 1
                else:
                    stats.deduplicated += 1

        # Already expired batches (handled distinctly with critical severity)
        for batch in expired_batches:
            if batch.expiry_date is None:
                continue
            exp_source = getattr(batch, "expiry_source", None) or "none"
            exp_confirmed = bool(getattr(batch, "expiry_confirmed", False))
            is_estimated = exp_source == "default_shelf_life_estimated" and not exp_confirmed
            expiry_provenance = "estimated" if is_estimated else "confirmed"

            dedup_key = f"expiry:expired:{batch.id}:{batch.expiry_date.isoformat()}"
            prefix = "[Perkiraan] " if is_estimated else ""
            title = f"{prefix}Batch Sudah Kedaluwarsa: {batch.product_name_snapshot}"
            provenance_note = (
                " Perkiraan masa simpan ini belum dikonfirmasi; periksa kondisi fisik kemasan."
                if is_estimated
                else ""
            )
            message = (
                f"Batch {batch.batch_code} ({batch.product_name_snapshot}) telah melewati "
                f"tanggal kedaluwarsa ({batch.expiry_date.isoformat()}) dengan sisa "
                f"{batch.remaining_quantity} {batch.unit_snapshot}. Stok ini tidak dialokasikan "
                f"untuk penjualan normal dan memerlukan penyesuaian stok.{provenance_note}"
            )
            meta = {
                "alert_subtype": "expired",
                "expiry_provenance": expiry_provenance,
                "expiry_source": exp_source,
                "expiry_confirmed": exp_confirmed,
                "batch_id": str(batch.id),
                "batch_code": batch.batch_code,
                "product_id": str(batch.product_id),
                "product_name": batch.product_name_snapshot,
                "remaining_quantity": batch.remaining_quantity,
                "expiry_date": batch.expiry_date.isoformat(),
                "threshold_days": threshold_days,
                "trace_endpoint": f"/api/v1/traceability/batches/{batch.id}",
            }

            target_users = list(recipients)
            if batch.source_type == "consignment" and batch.supplier_id is not None:
                sup_user = sup_cache.get(batch.supplier_id)
                if sup_user is not None:
                    target_users.append(sup_user)

            for user in target_users:
                active_pairs.add((user.id, dedup_key))
                _, created = self._notif_service.create_or_keep_alert(
                    store_id=store_id,
                    recipient_user_id=user.id,
                    recipient_role=user.role,
                    notification_type=NotificationType.EXPIRY_WARNING,
                    severity=NotificationSeverity.CRITICAL,
                    title=title,
                    message=message,
                    deduplication_key=dedup_key,
                    related_entity_type="inventory_batch",
                    related_entity_id=batch.id,
                    metadata=meta,
                    existing_active_map=existing_active_map,
                )
                stats.active += 1
                if created:
                    stats.created += 1
                else:
                    stats.deduplicated += 1

        stats.resolved = self._notif_service.resolve_stale_alerts(
            store_id=store_id,
            notification_types=(NotificationType.EXPIRY_WARNING,),
            active_recipient_keys=active_pairs,
            reason="Batch tidak lagi berada dalam kondisi mendekati atau melewati kedaluwarsa.",
            preloaded_active_rows=active_rows,
        )
        return stats

    # ---- 2. Critical Stock Alerts (FR-035, strictly configurable) ----

    def evaluate_low_stock_alerts(
        self,
        store_id: uuid.UUID,
        *,
        as_of_date: date | None = None,
        store: Store | None = None,
        store_managers: list[User] | None = None,
        preloaded_active_rows: list[Notification] | None = None,
    ) -> _EngineSweepStats:
        """Detect products at or below configured min_stock_threshold; skip unconfigured ones."""
        stats = _EngineSweepStats()
        resolved_store = store if store is not None else self._notif_repo.get_store_by_id(store_id)
        if resolved_store is None:
            return stats

        prefs = parse_store_preferences(resolved_store.notification_preferences_json)
        if not (prefs.in_app_enabled and prefs.low_stock_alerts_enabled):
            return stats

        tz_name = resolved_store.timezone or DEFAULT_BUSINESS_TIMEZONE
        reference_date = as_of_date or get_business_today(tz_name)
        default_threshold = resolved_store.default_min_stock_threshold

        recipients = (
            store_managers
            if store_managers is not None
            else self._notif_repo.list_active_store_users_by_roles(
                store_id=store_id,
                roles=(UserRole.STORE_OWNER, UserRole.STORE_ADMIN),
            )
        )
        rows = self._dash_repo.aggregate_inventory_by_product(
            store_id=store_id,
            reference_date=reference_date,
        )
        active_rows = (
            preloaded_active_rows
            if preloaded_active_rows is not None
            else self._notif_repo.list_active_for_store_types(
                store_id=store_id,
                notification_types=(NotificationType.LOW_STOCK,),
            )
        )
        existing_active_map: dict[tuple[uuid.UUID, str], Notification] = {
            (r.recipient_user_id, r.deduplication_key): r for r in active_rows
        }

        active_pairs: set[tuple[uuid.UUID, str]] = set()
        for row in rows:
            prod_threshold = row["min_stock_threshold"]
            if prod_threshold is not None:
                effective_threshold: int | None = int(prod_threshold)
                threshold_source = "product"
            elif default_threshold is not None:
                effective_threshold = int(default_threshold)
                threshold_source = "store_default"
            else:
                # PRD does not fix an arbitrary default; skip cleanly without guessing!
                stats.unconfigured_products += 1
                continue

            avail = int(row["available_sellable_units"])
            if avail > effective_threshold:
                continue

            product_id: uuid.UUID = row["product_id"]
            dedup_key = f"low_stock:{product_id}"
            severity = NotificationSeverity.CRITICAL if avail == 0 else NotificationSeverity.WARNING
            title = (
                f"Stok Habis: {row['product_name']}"
                if avail == 0
                else f"Stok Kritis: {row['product_name']}"
            )
            message = (
                f"Stok tersedia '{row['product_name']}' tersisa {avail} {row['unit']} "
                f"(ambang minimum: {effective_threshold} {row['unit']}, "
                f"direservasi: {row['reserved_units']} {row['unit']})."
            )
            meta = {
                "product_id": str(product_id),
                "product_name": row["product_name"],
                "available_sellable_units": avail,
                "on_hand_units": int(row["on_hand_units"]),
                "reserved_units": int(row["reserved_units"]),
                "min_stock_threshold": effective_threshold,
                "threshold_source": threshold_source,
            }

            for user in recipients:
                active_pairs.add((user.id, dedup_key))
                _, created = self._notif_service.create_or_keep_alert(
                    store_id=store_id,
                    recipient_user_id=user.id,
                    recipient_role=user.role,
                    notification_type=NotificationType.LOW_STOCK,
                    severity=severity,
                    title=title,
                    message=message,
                    deduplication_key=dedup_key,
                    related_entity_type="product",
                    related_entity_id=product_id,
                    metadata=meta,
                    existing_active_map=existing_active_map,
                )
                stats.active += 1
                if created:
                    stats.created += 1
                else:
                    stats.deduplicated += 1

        stats.resolved = self._notif_service.resolve_stale_alerts(
            store_id=store_id,
            notification_types=(NotificationType.LOW_STOCK,),
            active_recipient_keys=active_pairs,
            reason="Stok tersedia telah kembali di atas ambang minimum atau ambang dinonaktifkan.",
            preloaded_active_rows=active_rows,
        )
        return stats

    # ---- 3. Supplier Reconciliation & Report Approval Alerts (FR-036) ----

    def evaluate_reconciliation_alerts(
        self,
        store_id: uuid.UUID,
        *,
        store: Store | None = None,
        store_managers: list[User] | None = None,
        preloaded_active_rows: list[Notification] | None = None,
        supplier_user_cache: dict[uuid.UUID, User | None] | None = None,
    ) -> _EngineSweepStats:
        """Sync Phase 11 report approval & supplier settlement alerts without mutating data."""
        stats = _EngineSweepStats()
        resolved_store = store if store is not None else self._notif_repo.get_store_by_id(store_id)
        if resolved_store is None:
            return stats

        prefs = parse_store_preferences(resolved_store.notification_preferences_json)
        if not (prefs.in_app_enabled and prefs.reconciliation_alerts_enabled):
            return stats

        managers = (
            store_managers
            if store_managers is not None
            else self._notif_repo.list_active_store_users_by_roles(
                store_id=store_id,
                roles=(UserRole.STORE_OWNER, UserRole.STORE_ADMIN),
            )
        )
        owners = [u for u in managers if u.role == UserRole.STORE_OWNER.value]

        reports = list(
            self._session.scalars(
                select(FinancialReport)
                .options(
                    selectinload(FinancialReport.settlement_statements).selectinload(
                        SupplierSettlementStatement.supplier
                    )
                )
                .where(
                    FinancialReport.store_id == store_id,
                    FinancialReport.status.in_(
                        [
                            FinancialReportStatus.DRAFT.value,
                            FinancialReportStatus.PENDING_APPROVAL.value,
                            FinancialReportStatus.APPROVED.value,
                        ]
                    ),
                )
            ).all()
        )

        active_rows = (
            preloaded_active_rows
            if preloaded_active_rows is not None
            else self._notif_repo.list_active_for_store_types(
                store_id=store_id,
                notification_types=(
                    NotificationType.REPORT_APPROVAL_REQUIRED,
                    NotificationType.RECONCILIATION_REVIEW,
                ),
            )
        )
        existing_active_map: dict[tuple[uuid.UUID, str], Notification] = {
            (r.recipient_user_id, r.deduplication_key): r for r in active_rows
        }

        sup_cache = supplier_user_cache if supplier_user_cache is not None else {}
        missing_supplier_ids = list(
            dict.fromkeys(
                st.supplier_id
                for report in reports
                if report.status == FinancialReportStatus.APPROVED.value
                for st in report.settlement_statements
                if st.status == SettlementStatus.READY_FOR_SETTLEMENT.value
                and st.supplier_id not in sup_cache
            )
        )
        if missing_supplier_ids:
            loaded_suppliers = self._notif_repo.list_active_supplier_users_by_ids(
                missing_supplier_ids
            )
            for sup_id in missing_supplier_ids:
                sup_cache[sup_id] = loaded_suppliers.get(sup_id)

        active_pairs: set[tuple[uuid.UUID, str]] = set()

        for report in reports:
            # (a) Report waiting for store owner approval -> store_owner ONLY
            if report.status == FinancialReportStatus.PENDING_APPROVAL.value:
                dedup_key = f"report_approval:{report.id}:v{report.version}"
                title = f"Persetujuan Laporan Diperlukan: {report.report_number}"
                message = (
                    f"Laporan keuangan operasional {report.report_number} periode "
                    f"{report.period_start.isoformat()} s/d {report.period_end.isoformat()} "
                    f"(estimasi hak pemasok Rp {report.supplier_entitlement_total:,.2f}) "
                    "menunggu pemeriksaan dan persetujuan pemilik toko."
                )
                meta = {
                    "financial_report_id": str(report.id),
                    "report_number": report.report_number,
                    "version": report.version,
                    "status": report.status,
                    "period_start": report.period_start.isoformat(),
                    "period_end": report.period_end.isoformat(),
                    "supplier_entitlement_total": str(report.supplier_entitlement_total),
                }
                for owner in owners:
                    active_pairs.add((owner.id, dedup_key))
                    _, created = self._notif_service.create_or_keep_alert(
                        store_id=store_id,
                        recipient_user_id=owner.id,
                        recipient_role=owner.role,
                        notification_type=NotificationType.REPORT_APPROVAL_REQUIRED,
                        severity=NotificationSeverity.WARNING,
                        title=title,
                        message=message,
                        deduplication_key=dedup_key,
                        related_entity_type="financial_report",
                        related_entity_id=report.id,
                        metadata=meta,
                        existing_active_map=existing_active_map,
                    )
                    stats.active += 1
                    if created:
                        stats.created += 1
                    else:
                        stats.deduplicated += 1

            # (b) Draft/pending report with unresolved data quality / consignment terms issues
            if (
                report.status
                in {
                    FinancialReportStatus.DRAFT.value,
                    FinancialReportStatus.PENDING_APPROVAL.value,
                }
                and report.has_unresolved_issues
            ):
                dedup_key = f"reconciliation:report_issues:{report.id}:v{report.version}"
                title = f"Pemeriksaan Rekonsiliasi Diperlukan: {report.report_number}"
                message = (
                    f"Laporan {report.report_number} memiliki catatan data atau ketentuan "
                    "konsinyasi yang belum terselesaikan dan memerlukan peninjauan."
                )
                meta = {
                    "financial_report_id": str(report.id),
                    "report_number": report.report_number,
                    "version": report.version,
                    "warning_count": len(report.data_quality_warnings_json or []),
                }
                for mgr in managers:
                    active_pairs.add((mgr.id, dedup_key))
                    _, created = self._notif_service.create_or_keep_alert(
                        store_id=store_id,
                        recipient_user_id=mgr.id,
                        recipient_role=mgr.role,
                        notification_type=NotificationType.RECONCILIATION_REVIEW,
                        severity=NotificationSeverity.WARNING,
                        title=title,
                        message=message,
                        deduplication_key=dedup_key,
                        related_entity_type="financial_report",
                        related_entity_id=report.id,
                        metadata=meta,
                        existing_active_map=existing_active_map,
                    )
                    stats.active += 1
                    if created:
                        stats.created += 1
                    else:
                        stats.deduplicated += 1

            # (c) Approved report supplier settlements ready for manual payout or disputed
            if report.status == FinancialReportStatus.APPROVED.value:
                for st in report.settlement_statements:
                    sup_name = st.supplier.name if st.supplier is not None else str(st.supplier_id)
                    if st.status == SettlementStatus.READY_FOR_SETTLEMENT.value:
                        owner_key = f"reconciliation:settlement_ready:{st.id}"
                        owner_title = f"Bagi Hasil Siap Diselesaikan: {sup_name}"
                        owner_msg = (
                            f"Pernyataan bagi hasil {st.statement_number} untuk {sup_name} "
                            f"(Rp {st.supplier_entitlement_amount:,.2f}) telah disetujui dan "
                            "menunggu pencatatan penyelesaian manual oleh pemilik toko."
                        )
                        meta = {
                            "statement_id": str(st.id),
                            "statement_number": st.statement_number,
                            "financial_report_id": str(report.id),
                            "supplier_id": str(st.supplier_id),
                            "supplier_name": sup_name,
                            "supplier_entitlement_amount": str(st.supplier_entitlement_amount),
                            "status": st.status,
                        }
                        for owner in owners:
                            active_pairs.add((owner.id, owner_key))
                            _, created = self._notif_service.create_or_keep_alert(
                                store_id=store_id,
                                recipient_user_id=owner.id,
                                recipient_role=owner.role,
                                notification_type=NotificationType.RECONCILIATION_REVIEW,
                                severity=NotificationSeverity.INFO,
                                title=owner_title,
                                message=owner_msg,
                                deduplication_key=owner_key,
                                related_entity_type="supplier_settlement_statement",
                                related_entity_id=st.id,
                                metadata=meta,
                                existing_active_map=existing_active_map,
                            )
                            stats.active += 1
                            if created:
                                stats.created += 1
                            else:
                                stats.deduplicated += 1

                        # Supplier receives notification ONLY for their OWN approved statement!
                        sup_user = sup_cache.get(st.supplier_id)
                        if sup_user is not None:
                            sup_key = f"reconciliation:supplier_statement_ready:{st.id}"
                            active_pairs.add((sup_user.id, sup_key))
                            _, created = self._notif_service.create_or_keep_alert(
                                store_id=store_id,
                                recipient_user_id=sup_user.id,
                                recipient_role=sup_user.role,
                                notification_type=NotificationType.RECONCILIATION_REVIEW,
                                severity=NotificationSeverity.INFO,
                                title=f"Laporan Bagi Hasil Disetujui: {st.statement_number}",
                                message=(
                                    f"Laporan bagi hasil periode {st.period_start.isoformat()} "
                                    f"s/d {st.period_end.isoformat()} dengan hak pemasok "
                                    f"Rp {st.supplier_entitlement_amount:,.2f} telah disetujui "
                                    "dan siap diselesaikan."
                                ),
                                deduplication_key=sup_key,
                                related_entity_type="supplier_settlement_statement",
                                related_entity_id=st.id,
                                metadata={
                                    "statement_id": str(st.id),
                                    "statement_number": st.statement_number,
                                    "supplier_id": str(st.supplier_id),
                                    "supplier_entitlement_amount": str(
                                        st.supplier_entitlement_amount
                                    ),
                                    "status": st.status,
                                },
                                existing_active_map=existing_active_map,
                            )
                            stats.active += 1
                            if created:
                                stats.created += 1
                            else:
                                stats.deduplicated += 1

                    elif st.status == SettlementStatus.DISPUTED.value:
                        disp_key = f"reconciliation:settlement_disputed:{st.id}"
                        for mgr in managers:
                            active_pairs.add((mgr.id, disp_key))
                            _, created = self._notif_service.create_or_keep_alert(
                                store_id=store_id,
                                recipient_user_id=mgr.id,
                                recipient_role=mgr.role,
                                notification_type=NotificationType.RECONCILIATION_REVIEW,
                                severity=NotificationSeverity.CRITICAL,
                                title=f"Sengketa Bagi Hasil Pemasok: {sup_name}",
                                message=(
                                    f"Pernyataan bagi hasil {st.statement_number} untuk {sup_name} "
                                    "berstatus sengketa (disputed) dan memerlukan pemeriksaan."
                                ),
                                deduplication_key=disp_key,
                                related_entity_type="supplier_settlement_statement",
                                related_entity_id=st.id,
                                metadata={
                                    "statement_id": str(st.id),
                                    "statement_number": st.statement_number,
                                    "supplier_id": str(st.supplier_id),
                                    "status": st.status,
                                },
                                existing_active_map=existing_active_map,
                            )
                            stats.active += 1
                            if created:
                                stats.created += 1
                            else:
                                stats.deduplicated += 1

        stats.resolved = self._notif_service.resolve_stale_alerts(
            store_id=store_id,
            notification_types=(
                NotificationType.REPORT_APPROVAL_REQUIRED,
                NotificationType.RECONCILIATION_REVIEW,
            ),
            active_recipient_keys=active_pairs,
            reason="Laporan atau pernyataan bagi hasil terkait telah disetujui/diselesaikan.",
            preloaded_active_rows=active_rows,
        )
        return stats

    # ---- 4. Transaction Status Alerts (Optional event hook for payment failures/recon) ----

    def emit_transaction_status_alert(
        self,
        *,
        store_id: uuid.UUID,
        sale_id: uuid.UUID,
        transaction_number: str,
        status_label: str,
        message: str,
        severity: NotificationSeverity = NotificationSeverity.WARNING,
        cashier_id: uuid.UUID | None = None,
    ) -> int:
        """Emit deduplicated TRANSACTION_STATUS alert for owners and originating cashier."""
        store = self._notif_repo.get_store_by_id(store_id)
        if store is None:
            return 0
        prefs = parse_store_preferences(store.notification_preferences_json)
        if not (prefs.in_app_enabled and prefs.transaction_alerts_enabled):
            return 0

        targets = list(
            self._notif_repo.list_active_store_users_by_roles(
                store_id=store_id,
                roles=(UserRole.STORE_OWNER,),
            )
        )
        seen_ids = {u.id for u in targets}
        if cashier_id is not None and cashier_id not in seen_ids:
            from app.db.models.user import User

            cashier = self._session.get(User, cashier_id)
            if cashier is not None and cashier.is_active and cashier.store_id == store_id:
                targets.append(cashier)

        dedup_key = f"tx_status:{sale_id}:{status_label}"
        created_count = 0
        for user in targets:
            _, created = self._notif_service.create_or_keep_alert(
                store_id=store_id,
                recipient_user_id=user.id,
                recipient_role=user.role,
                notification_type=NotificationType.TRANSACTION_STATUS,
                severity=severity,
                title=f"Status Transaksi {transaction_number}: {status_label}",
                message=message,
                deduplication_key=dedup_key,
                related_entity_type="sale",
                related_entity_id=sale_id,
                metadata={
                    "sale_id": str(sale_id),
                    "transaction_number": transaction_number,
                    "status": status_label,
                },
            )
            if created:
                created_count += 1
        return created_count

    # ---- Unified Store Evaluation Runner (CLI + On-Demand API) ----

    def evaluate_store_alerts(
        self,
        store_id: uuid.UUID,
        *,
        as_of_date: date | None = None,
        commit: bool = True,
    ) -> AlertEvaluationResultResponse:
        """Run expiry, critical stock, and reconciliation alert checks idempotently."""
        store = self._notif_repo.get_store_by_id(store_id)
        if store is None:
            raise NotFoundError("Store was not found.")
        tz_name = store.timezone or DEFAULT_BUSINESS_TIMEZONE
        reference_date = as_of_date or get_business_today(tz_name)
        prefs = parse_store_preferences(store.notification_preferences_json)

        enabled_types: list[NotificationType] = []
        if prefs.in_app_enabled:
            if prefs.expiry_alerts_enabled:
                enabled_types.append(NotificationType.EXPIRY_WARNING)
            if prefs.low_stock_alerts_enabled:
                enabled_types.append(NotificationType.LOW_STOCK)
            if prefs.reconciliation_alerts_enabled:
                enabled_types.extend(
                    (
                        NotificationType.REPORT_APPROVAL_REQUIRED,
                        NotificationType.RECONCILIATION_REVIEW,
                    )
                )

        store_managers: list[User] = []
        active_by_type: dict[str, list[Notification]] = {}
        if enabled_types:
            store_managers = self._notif_repo.list_active_store_users_by_roles(
                store_id=store_id,
                roles=(UserRole.STORE_OWNER, UserRole.STORE_ADMIN),
            )
            all_active_rows = self._notif_repo.list_active_for_store_types(
                store_id=store_id,
                notification_types=tuple(enabled_types),
            )
            for row in all_active_rows:
                active_by_type.setdefault(row.notification_type, []).append(row)

        shared_supplier_cache: dict[uuid.UUID, User | None] = {}
        exp_stats = self.evaluate_expiry_alerts(
            store_id,
            as_of_date=reference_date,
            store=store,
            store_managers=store_managers,
            preloaded_active_rows=active_by_type.get(NotificationType.EXPIRY_WARNING.value, []),
            supplier_user_cache=shared_supplier_cache,
        )
        stock_stats = self.evaluate_low_stock_alerts(
            store_id,
            as_of_date=reference_date,
            store=store,
            store_managers=store_managers,
            preloaded_active_rows=active_by_type.get(NotificationType.LOW_STOCK.value, []),
        )
        recon_active_rows = [
            *active_by_type.get(NotificationType.REPORT_APPROVAL_REQUIRED.value, []),
            *active_by_type.get(NotificationType.RECONCILIATION_REVIEW.value, []),
        ]
        recon_stats = self.evaluate_reconciliation_alerts(
            store_id,
            store=store,
            store_managers=store_managers,
            preloaded_active_rows=recon_active_rows,
            supplier_user_cache=shared_supplier_cache,
        )

        if commit:
            self._session.commit()

        return AlertEvaluationResultResponse(
            store_id=store_id,
            evaluated_at=datetime.now(UTC),
            as_of_date=reference_date,
            created_count=exp_stats.created + stock_stats.created + recon_stats.created,
            deduplicated_existing_count=(
                exp_stats.deduplicated + stock_stats.deduplicated + recon_stats.deduplicated
            ),
            auto_resolved_count=exp_stats.resolved + stock_stats.resolved + recon_stats.resolved,
            expiry_alerts_active=exp_stats.active,
            low_stock_alerts_active=stock_stats.active,
            reconciliation_alerts_active=recon_stats.active,
            unconfigured_min_stock_products_count=stock_stats.unconfigured_products,
        )

    def evaluate_store_alerts_for_actor(
        self,
        actor: AuthContext,
        *,
        as_of_date: date | None = None,
        store_id: uuid.UUID | None = None,
    ) -> AlertEvaluationResultResponse:
        """Authorized wrapper for on-demand store alert evaluation API."""
        if not actor.has_permission(Permission.NOTIFICATIONS_MANAGE):
            raise ForbiddenError("Insufficient permissions to evaluate store alerts.")
        scoped_store_id = assert_store_parameter_matches_scope(actor, store_id)
        return self.evaluate_store_alerts(scoped_store_id, as_of_date=as_of_date, commit=True)
