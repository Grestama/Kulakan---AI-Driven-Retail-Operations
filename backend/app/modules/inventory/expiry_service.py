"""Expiry Monitoring service (FR-025) decoupled cleanly from notification delivery."""

import uuid
from datetime import date

from sqlalchemy.orm import Session

from app.core.security.dependencies import (
    AuthContext,
    assert_same_store,
    assert_store_parameter_matches_scope,
    assert_supplier_ownership,
)
from app.core.security.permissions import Permission, UserRole
from app.modules.audit.service import AuditService
from app.modules.inventory.exceptions import InvalidInventoryDataError, InventoryBatchNotFoundError
from app.modules.inventory.policy import (
    DEFAULT_BUSINESS_TIMEZONE,
    DEFAULT_EXPIRY_WARNING_DAYS,
    MAX_EXPIRY_WARNING_DAYS,
    MIN_EXPIRY_WARNING_DAYS,
    get_business_today,
    validate_timezone_name,
)
from app.modules.inventory.repository import InventoryRepository
from app.modules.inventory.schemas import (
    ExpiryMonitorResponse,
    ExpiryOverviewResponse,
    InventorySettingsResponse,
    UpdateInventorySettingsRequest,
)
from app.modules.inventory.serializers import to_batch_response
from app.shared.exceptions.base import ForbiddenError, NotFoundError


class ExpiryMonitoringService:
    """Read-only expiry detection & configurable store threshold management (FR-025)."""

    def __init__(self, session: Session) -> None:
        self._session = session
        self._repo = InventoryRepository(session)
        self._audit = AuditService(session)

    def _resolve_read_scope(
        self,
        actor: AuthContext,
        *,
        store_id_filter: uuid.UUID | None,
        supplier_id_filter: uuid.UUID | None,
    ) -> tuple[uuid.UUID, uuid.UUID | None]:
        if actor.role == UserRole.SUPPLIER:
            if actor.supplier_id is None or actor.store_id is None:
                raise ForbiddenError(
                    "Supplier account is not linked to an active supplier profile."
                )
            if supplier_id_filter is not None and supplier_id_filter != actor.supplier_id:
                raise ForbiddenError(
                    "Cannot access expiry monitoring data belonging to another supplier."
                )
            if store_id_filter is not None and store_id_filter != actor.store_id:
                raise ForbiddenError("Client-supplied store_id does not match authorized store.")
            return actor.store_id, actor.supplier_id

        if not actor.has_permission(Permission.INVENTORY_READ):
            raise ForbiddenError("Insufficient permissions to monitor batch expirations.")
        effective_store_id = assert_store_parameter_matches_scope(actor, store_id_filter)
        return effective_store_id, supplier_id_filter

    def _get_store_policy(self, store_id: uuid.UUID) -> tuple[str, int]:
        store = self._repo.get_store_by_id(store_id)
        if store is None:
            return DEFAULT_BUSINESS_TIMEZONE, DEFAULT_EXPIRY_WARNING_DAYS
        return store.timezone, store.expiry_warning_days

    def _assert_batch_filter_access(
        self,
        actor: AuthContext,
        batch_id: uuid.UUID | None,
    ) -> None:
        if batch_id is None:
            return
        target_batch = self._repo.get_batch_by_id(batch_id)
        if target_batch is None:
            raise InventoryBatchNotFoundError("Inventory batch was not found.")
        if actor.role == UserRole.SUPPLIER:
            assert_supplier_ownership(actor, resource_supplier_id=target_batch.supplier_id)
        else:
            assert_same_store(actor, target_batch.store_id)

    def list_near_expiry(
        self,
        actor: AuthContext,
        *,
        store_id_filter: uuid.UUID | None = None,
        product_id: uuid.UUID | None = None,
        supplier_id: uuid.UUID | None = None,
        batch_id: uuid.UUID | None = None,
        threshold_days: int | None = None,
        as_of_date: date | None = None,
        include_zero_stock: bool = False,
    ) -> ExpiryMonitorResponse:
        """Identify non-expired batches expiring within the store or requested threshold."""
        effective_store_id, effective_supplier_id = self._resolve_read_scope(
            actor,
            store_id_filter=store_id_filter,
            supplier_id_filter=supplier_id,
        )
        self._assert_batch_filter_access(actor, batch_id)
        tz_name, store_threshold = self._get_store_policy(effective_store_id)
        effective_threshold = store_threshold if threshold_days is None else threshold_days
        if (
            effective_threshold < MIN_EXPIRY_WARNING_DAYS
            or effective_threshold > MAX_EXPIRY_WARNING_DAYS
        ):
            raise InvalidInventoryDataError(
                f"threshold_days must be between {MIN_EXPIRY_WARNING_DAYS} and "
                f"{MAX_EXPIRY_WARNING_DAYS}."
            )

        reference_date = as_of_date or get_business_today(tz_name)
        batches = self._repo.list_near_expiry_batches(
            store_id=effective_store_id,
            reference_date=reference_date,
            threshold_days=effective_threshold,
            product_id=product_id,
            supplier_id=effective_supplier_id,
            batch_id=batch_id,
            include_zero_stock=include_zero_stock,
        )
        items = [
            to_batch_response(
                b,
                reference_date=reference_date,
                threshold_days=effective_threshold,
            )
            for b in batches
        ]
        return ExpiryMonitorResponse(
            store_id=effective_store_id,
            as_of_date=reference_date,
            threshold_days=effective_threshold,
            category="near_expiry",
            total=len(items),
            items=items,
        )

    def list_expired(
        self,
        actor: AuthContext,
        *,
        store_id_filter: uuid.UUID | None = None,
        product_id: uuid.UUID | None = None,
        supplier_id: uuid.UUID | None = None,
        batch_id: uuid.UUID | None = None,
        as_of_date: date | None = None,
        include_zero_stock: bool = False,
    ) -> ExpiryMonitorResponse:
        """Identify batches that have crossed the expiration boundary without mutating stock."""
        effective_store_id, effective_supplier_id = self._resolve_read_scope(
            actor,
            store_id_filter=store_id_filter,
            supplier_id_filter=supplier_id,
        )
        self._assert_batch_filter_access(actor, batch_id)
        tz_name, store_threshold = self._get_store_policy(effective_store_id)
        reference_date = as_of_date or get_business_today(tz_name)
        batches = self._repo.list_expired_batches(
            store_id=effective_store_id,
            reference_date=reference_date,
            product_id=product_id,
            supplier_id=effective_supplier_id,
            batch_id=batch_id,
            include_zero_stock=include_zero_stock,
        )
        items = [
            to_batch_response(
                b,
                reference_date=reference_date,
                threshold_days=store_threshold,
            )
            for b in batches
        ]
        return ExpiryMonitorResponse(
            store_id=effective_store_id,
            as_of_date=reference_date,
            threshold_days=store_threshold,
            category="expired",
            total=len(items),
            items=items,
        )

    def get_expiry_overview(
        self,
        actor: AuthContext,
        *,
        store_id_filter: uuid.UUID | None = None,
        product_id: uuid.UUID | None = None,
        supplier_id: uuid.UUID | None = None,
        batch_id: uuid.UUID | None = None,
        threshold_days: int | None = None,
        as_of_date: date | None = None,
        include_zero_stock: bool = False,
    ) -> ExpiryOverviewResponse:
        """Return 4-category expiry overview without inventing null expiry dates."""
        effective_store_id, effective_supplier_id = self._resolve_read_scope(
            actor,
            store_id_filter=store_id_filter,
            supplier_id_filter=supplier_id,
        )
        self._assert_batch_filter_access(actor, batch_id)
        tz_name, store_threshold = self._get_store_policy(effective_store_id)
        effective_threshold = store_threshold if threshold_days is None else threshold_days
        if (
            effective_threshold < MIN_EXPIRY_WARNING_DAYS
            or effective_threshold > MAX_EXPIRY_WARNING_DAYS
        ):
            raise InvalidInventoryDataError(
                f"threshold_days must be between {MIN_EXPIRY_WARNING_DAYS} and "
                f"{MAX_EXPIRY_WARNING_DAYS}."
            )

        reference_date = as_of_date or get_business_today(tz_name)
        expired_raw = self._repo.list_expired_batches(
            store_id=effective_store_id,
            reference_date=reference_date,
            product_id=product_id,
            supplier_id=effective_supplier_id,
            batch_id=batch_id,
            include_zero_stock=include_zero_stock,
        )
        near_raw = self._repo.list_near_expiry_batches(
            store_id=effective_store_id,
            reference_date=reference_date,
            threshold_days=effective_threshold,
            product_id=product_id,
            supplier_id=effective_supplier_id,
            batch_id=batch_id,
            include_zero_stock=include_zero_stock,
        )
        unknown_raw = self._repo.list_unknown_expiry_batches(
            store_id=effective_store_id,
            product_id=product_id,
            supplier_id=effective_supplier_id,
            batch_id=batch_id,
            include_zero_stock=include_zero_stock,
        )

        expired_items = [
            to_batch_response(b, reference_date=reference_date, threshold_days=effective_threshold)
            for b in expired_raw
        ]
        today_items = []
        near_items = []
        for b in near_raw:
            dto = to_batch_response(
                b, reference_date=reference_date, threshold_days=effective_threshold
            )
            if dto.fefo_priority_bucket.value == "expires_today":
                today_items.append(dto)
            else:
                near_items.append(dto)
        unknown_items = [
            to_batch_response(b, reference_date=reference_date, threshold_days=effective_threshold)
            for b in unknown_raw
        ]
        return ExpiryOverviewResponse(
            store_id=effective_store_id,
            as_of_date=reference_date,
            threshold_days=effective_threshold,
            expired=expired_items,
            expires_today=today_items,
            near_expiry=near_items,
            unknown_expiry=unknown_items,
            counts={
                "expired": len(expired_items),
                "expires_today": len(today_items),
                "near_expiry": len(near_items),
                "unknown_expiry": len(unknown_items),
            },
        )

    def get_settings(self, actor: AuthContext) -> InventorySettingsResponse:
        """Retrieve store expiry monitoring threshold and business timezone."""
        if not actor.has_permission(Permission.INVENTORY_READ):
            raise ForbiddenError("Insufficient permissions to view inventory settings.")
        store_id = assert_store_parameter_matches_scope(actor, None)
        store = self._repo.get_store_by_id(store_id)
        if store is None:
            raise NotFoundError("Store was not found.")
        return InventorySettingsResponse(
            store_id=store.id,
            timezone=store.timezone,
            expiry_warning_days=store.expiry_warning_days,
        )

    def update_settings(
        self,
        actor: AuthContext,
        payload: UpdateInventorySettingsRequest,
    ) -> InventorySettingsResponse:
        """Update store-configurable expiry warning threshold and business timezone."""
        if not actor.has_permission(Permission.SETTINGS_MANAGE):
            raise ForbiddenError("Insufficient permissions to update inventory settings.")
        store_id = assert_store_parameter_matches_scope(actor, None)
        store = self._repo.get_store_by_id(store_id)
        if store is None:
            raise NotFoundError("Store was not found.")

        fields_set = payload.model_fields_set
        changes: dict[str, dict[str, object]] = {}
        if "expiry_warning_days" in fields_set:
            if payload.expiry_warning_days is None:
                raise InvalidInventoryDataError("expiry_warning_days cannot be null.")
            if payload.expiry_warning_days != store.expiry_warning_days:
                changes["expiry_warning_days"] = {
                    "old": store.expiry_warning_days,
                    "new": payload.expiry_warning_days,
                }
                store.expiry_warning_days = payload.expiry_warning_days

        if "timezone" in fields_set:
            if payload.timezone is None:
                raise InvalidInventoryDataError("timezone cannot be null.")
            validated_tz = validate_timezone_name(payload.timezone)
            if validated_tz != store.timezone:
                changes["timezone"] = {"old": store.timezone, "new": validated_tz}
                store.timezone = validated_tz

        if changes:
            self._audit.record_event(
                store_id=store.id,
                actor_id=actor.user_id,
                action="inventory_settings.updated",
                entity_type="store",
                entity_id=store.id,
                metadata={"changes": changes},
            )
            try:
                self._session.commit()
            except Exception:
                self._session.rollback()
                self._audit.discard_pending_events()
                raise
            self._audit.emit_committed_events()

        return InventorySettingsResponse(
            store_id=store.id,
            timezone=store.timezone,
            expiry_warning_days=store.expiry_warning_days,
        )
