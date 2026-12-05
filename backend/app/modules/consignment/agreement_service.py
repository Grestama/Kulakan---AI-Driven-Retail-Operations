"""Consignment Agreement business logic enforcing terms validation, approval & audit."""

import re
import uuid
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.security.dependencies import (
    AuthContext,
    assert_same_store,
    assert_store_parameter_matches_scope,
    assert_supplier_ownership,
)
from app.core.security.permissions import Permission, UserRole
from app.db.models.consignment_agreement import ConsignmentAgreement
from app.db.models.store import Store
from app.modules.audit.service import AuditService
from app.modules.consignment.exceptions import (
    AgreementExpiredOrInactiveError,
    AgreementNotFoundError,
    DuplicateAgreementNumberError,
    InvalidAgreementStateError,
    InvalidConsignmentDataError,
)
from app.modules.consignment.repository import ConsignmentRepository
from app.modules.consignment.schemas import (
    AgreementListResponse,
    AgreementResponse,
    AgreementStatus,
    CreateAgreementRequest,
    TerminateAgreementRequest,
    UpdateAgreementRequest,
)
from app.modules.inventory.policy import DEFAULT_BUSINESS_TIMEZONE, get_business_today
from app.modules.products.validators import clean_display_text
from app.modules.suppliers.exceptions import SupplierInactiveError, SupplierNotFoundError
from app.shared.exceptions.base import ForbiddenError

_AGREEMENT_NUMBER_PATTERN = re.compile(r"^[A-Z0-9][A-Z0-9./_-]{1,62}$")


def _validate_agreement_number(raw: str) -> str:
    cleaned = raw.strip().upper()
    if len(cleaned) > 64 or not _AGREEMENT_NUMBER_PATTERN.fullmatch(cleaned):
        raise InvalidConsignmentDataError(
            "Agreement number must be 2-63 characters using A-Z, 0-9, '.', '/', '_', or '-'."
        )
    return cleaned


def _validate_terms_data(raw_terms: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(raw_terms, dict) or not raw_terms:
        raise InvalidConsignmentDataError(
            "Agreement terms_data must be a non-empty JSON object of negotiated terms."
        )
    for key in raw_terms:
        if not isinstance(key, str) or not key.strip():
            raise InvalidConsignmentDataError(
                "Agreement terms_data keys must be non-empty strings."
            )
    return raw_terms


def _validate_dates(effective_from: date, effective_until: date | None) -> None:
    if effective_until is not None and effective_until < effective_from:
        raise InvalidConsignmentDataError(
            "Agreement effective_until date cannot be earlier than effective_from."
        )


class ConsignmentAgreementService:
    """Service managing ConsignmentAgreement lifecycle and authorization."""

    def __init__(self, session: Session) -> None:
        self._session = session
        self._repo = ConsignmentRepository(session)
        self._audit = AuditService(session)

    def _commit_with_audit(self, *, conflict_error: Exception | None = None) -> None:
        try:
            self._session.commit()
        except IntegrityError as exc:
            self._session.rollback()
            self._audit.discard_pending_events()
            if conflict_error is not None:
                raise conflict_error from exc
            raise
        except Exception:
            self._session.rollback()
            self._audit.discard_pending_events()
            raise
        self._audit.emit_committed_events()

    @staticmethod
    def _to_response(agreement: ConsignmentAgreement) -> AgreementResponse:
        return AgreementResponse(
            id=agreement.id,
            store_id=agreement.store_id,
            supplier_id=agreement.supplier_id,
            agreement_number=agreement.agreement_number,
            terms_summary=agreement.terms_summary,
            terms_data=agreement.terms_data,
            effective_from=agreement.effective_from,
            effective_until=agreement.effective_until,
            status=AgreementStatus(agreement.status),
            version=agreement.version,
            approved_by=agreement.approved_by,
            approved_at=agreement.approved_at,
            terminated_by=agreement.terminated_by,
            terminated_at=agreement.terminated_at,
            termination_reason=agreement.termination_reason,
            created_at=agreement.created_at,
            updated_at=agreement.updated_at,
            created_by=agreement.created_by,
            updated_by=agreement.updated_by,
        )

    def _get_authorized_agreement_for_manage(
        self,
        actor: AuthContext,
        agreement_id: uuid.UUID,
        *,
        required_permission: Permission = Permission.AGREEMENTS_MANAGE,
    ) -> ConsignmentAgreement:
        if not actor.has_permission(required_permission):
            raise ForbiddenError("Insufficient permissions to manage consignment agreements.")
        agreement = self._repo.get_agreement_by_id(agreement_id)
        if agreement is None:
            raise AgreementNotFoundError("Consignment agreement was not found.")
        assert_same_store(actor, agreement.store_id)
        return agreement

    def create_agreement(
        self,
        actor: AuthContext,
        payload: CreateAgreementRequest,
    ) -> AgreementResponse:
        """Create a draft or pending_approval consignment agreement for an active supplier."""
        if not actor.has_permission(Permission.AGREEMENTS_MANAGE):
            raise ForbiddenError("Insufficient permissions to create consignment agreements.")
        store_id = assert_store_parameter_matches_scope(actor, payload.store_id)

        if payload.initial_status not in {
            AgreementStatus.DRAFT,
            AgreementStatus.PENDING_APPROVAL,
        }:
            raise InvalidAgreementStateError(
                "New agreements must start as 'draft' or 'pending_approval' and require approval."
            )

        supplier = self._repo.get_supplier_by_id(payload.supplier_id)
        if supplier is None:
            raise SupplierNotFoundError("Supplier was not found.")
        assert_same_store(actor, supplier.store_id)
        if supplier.cooperation_status != "active":
            raise SupplierInactiveError(
                "Cannot create a consignment agreement for an inactive or suspended supplier."
            )

        agreement_number = _validate_agreement_number(payload.agreement_number)
        terms_summary = clean_display_text(
            payload.terms_summary,
            field_name="Terms summary",
            max_length=1000,
        )
        terms_data = _validate_terms_data(payload.terms_data)
        _validate_dates(payload.effective_from, payload.effective_until)

        if self._repo.get_agreement_by_number(store_id, agreement_number) is not None:
            raise DuplicateAgreementNumberError(
                f"Agreement number '{agreement_number}' already exists in this store."
            )

        agreement = ConsignmentAgreement(
            store_id=store_id,
            supplier_id=supplier.id,
            agreement_number=agreement_number,
            terms_summary=terms_summary,
            terms_data=terms_data,
            effective_from=payload.effective_from,
            effective_until=payload.effective_until,
            status=payload.initial_status.value,
            version=1,
            created_by=actor.user_id,
            updated_by=actor.user_id,
        )
        self._session.add(agreement)
        try:
            self._session.flush()
        except IntegrityError as exc:
            self._session.rollback()
            raise DuplicateAgreementNumberError(
                f"Agreement number '{agreement_number}' already exists in this store."
            ) from exc

        self._audit.record_event(
            store_id=store_id,
            actor_id=actor.user_id,
            action="consignment_agreement.created",
            entity_type="consignment_agreement",
            entity_id=agreement.id,
            metadata={
                "supplier_id": str(supplier.id),
                "agreement_number": agreement.agreement_number,
                "status": agreement.status,
                "effective_from": agreement.effective_from.isoformat(),
                "effective_until": (
                    agreement.effective_until.isoformat() if agreement.effective_until else None
                ),
                "version": agreement.version,
            },
        )
        self._commit_with_audit(
            conflict_error=DuplicateAgreementNumberError(
                f"Agreement number '{agreement_number}' already exists in this store."
            )
        )
        self._session.refresh(agreement)
        return self._to_response(agreement)

    def list_agreements(
        self,
        actor: AuthContext,
        *,
        store_id_filter: uuid.UUID | None = None,
        supplier_id_filter: uuid.UUID | None = None,
        status: AgreementStatus | None = None,
        offset: int = 0,
        limit: int = 50,
    ) -> AgreementListResponse:
        """List agreements scoped strictly to own store or linked supplier profile."""
        if actor.role == UserRole.SUPPLIER:
            if actor.supplier_id is None or actor.store_id is None:
                raise ForbiddenError(
                    "Supplier account is not linked to an active supplier profile."
                )
            if supplier_id_filter is not None and supplier_id_filter != actor.supplier_id:
                raise ForbiddenError(
                    "Cannot access consignment agreements belonging to another supplier."
                )
            if store_id_filter is not None and store_id_filter != actor.store_id:
                raise ForbiddenError("Client-supplied store_id does not match authorized store.")
            effective_store_id = actor.store_id
            effective_supplier_id: uuid.UUID | None = actor.supplier_id
        else:
            if not actor.has_permission(Permission.AGREEMENTS_READ):
                raise ForbiddenError("Insufficient permissions to view consignment agreements.")
            effective_store_id = assert_store_parameter_matches_scope(actor, store_id_filter)
            effective_supplier_id = supplier_id_filter

        items, total = self._repo.list_agreements(
            store_id=effective_store_id,
            supplier_id=effective_supplier_id,
            status=status,
            offset=offset,
            limit=limit,
        )
        return AgreementListResponse(
            items=[self._to_response(item) for item in items],
            total=total,
            offset=offset,
            limit=limit,
        )

    def get_agreement(
        self,
        actor: AuthContext,
        agreement_id: uuid.UUID,
    ) -> AgreementResponse:
        """Retrieve a consignment agreement enforcing store or linked supplier ownership."""
        agreement = self._repo.get_agreement_by_id(agreement_id)
        if agreement is None:
            raise AgreementNotFoundError("Consignment agreement was not found.")

        if actor.role == UserRole.SUPPLIER:
            assert_supplier_ownership(actor, resource_supplier_id=agreement.supplier_id)
            return self._to_response(agreement)

        if not actor.has_permission(Permission.AGREEMENTS_READ):
            raise ForbiddenError("Insufficient permissions to view consignment agreements.")
        assert_same_store(actor, agreement.store_id)
        return self._to_response(agreement)

    def update_agreement(
        self,
        actor: AuthContext,
        agreement_id: uuid.UUID,
        payload: UpdateAgreementRequest,
    ) -> AgreementResponse:
        """Update draft/pending/active agreement terms with full change & version traceability."""
        agreement = self._get_authorized_agreement_for_manage(actor, agreement_id)
        if agreement.status in {
            AgreementStatus.TERMINATED.value,
            AgreementStatus.EXPIRED.value,
        }:
            raise AgreementExpiredOrInactiveError(
                "Terminated or expired consignment agreements cannot be modified."
            )

        fields_set = payload.model_fields_set
        for req_field, label in (
            ("terms_summary", "Terms summary"),
            ("terms_data", "Terms data"),
            ("effective_from", "Effective from"),
        ):
            if req_field in fields_set and getattr(payload, req_field) is None:
                raise InvalidConsignmentDataError(f"{label} cannot be null.")

        changes: dict[str, dict[str, Any]] = {}

        if "terms_summary" in fields_set and payload.terms_summary is not None:
            cleaned_summary = clean_display_text(
                payload.terms_summary,
                field_name="Terms summary",
                max_length=1000,
            )
            if cleaned_summary != agreement.terms_summary:
                changes["terms_summary"] = {
                    "old": agreement.terms_summary,
                    "new": cleaned_summary,
                }
                agreement.terms_summary = cleaned_summary

        if "terms_data" in fields_set and payload.terms_data is not None:
            validated_terms = _validate_terms_data(payload.terms_data)
            if validated_terms != agreement.terms_data:
                changes["terms_data"] = {
                    "old": agreement.terms_data,
                    "new": validated_terms,
                }
                agreement.terms_data = validated_terms

        new_from = (
            payload.effective_from
            if ("effective_from" in fields_set and payload.effective_from is not None)
            else agreement.effective_from
        )
        new_until = (
            payload.effective_until
            if "effective_until" in fields_set
            else agreement.effective_until
        )
        _validate_dates(new_from, new_until)

        if new_from != agreement.effective_from:
            changes["effective_from"] = {
                "old": agreement.effective_from.isoformat(),
                "new": new_from.isoformat(),
            }
            agreement.effective_from = new_from

        if new_until != agreement.effective_until:
            changes["effective_until"] = {
                "old": (
                    agreement.effective_until.isoformat() if agreement.effective_until else None
                ),
                "new": new_until.isoformat() if new_until else None,
            }
            agreement.effective_until = new_until

        if changes:
            previous_version = agreement.version
            agreement.version = previous_version + 1
            agreement.updated_by = actor.user_id
            previous_status = agreement.status
            if previous_status == AgreementStatus.ACTIVE.value and not actor.has_permission(
                Permission.AGREEMENTS_APPROVE
            ):
                # Material edits to an approved agreement by a non-approver must not bypass
                # owner approval: the agreement returns to pending_approval.
                agreement.status = AgreementStatus.PENDING_APPROVAL.value
                agreement.approved_by = None
                agreement.approved_at = None
            audit_meta: dict[str, Any] = {
                "supplier_id": str(agreement.supplier_id),
                "previous_version": previous_version,
                "new_version": agreement.version,
                "previous_status": previous_status,
                "status": agreement.status,
                "changes": changes,
            }
            if payload.change_reason:
                audit_meta["change_reason"] = clean_display_text(
                    payload.change_reason,
                    field_name="Change reason",
                    max_length=255,
                )

            prev_val: dict[str, Any] = {
                "version": previous_version,
                "status": previous_status,
                **{k: v["old"] for k, v in changes.items()},
            }
            new_val: dict[str, Any] = {
                "version": agreement.version,
                "status": agreement.status,
                **{k: v["new"] for k, v in changes.items()},
            }
            self._audit.record_event(
                store_id=agreement.store_id,
                actor_id=actor.user_id,
                actor_role=actor.role.value,
                action="consignment_agreement.updated",
                entity_type="consignment_agreement",
                entity_id=agreement.id,
                previous_value=prev_val,
                new_value=new_val,
                metadata=audit_meta,
            )
            self._commit_with_audit()
            self._session.refresh(agreement)

        return self._to_response(agreement)

    def approve_agreement(
        self,
        actor: AuthContext,
        agreement_id: uuid.UUID,
    ) -> AgreementResponse:
        """Approve a consignment agreement (store_owner / agreements:approve only)."""
        agreement = self._get_authorized_agreement_for_manage(
            actor,
            agreement_id,
            required_permission=Permission.AGREEMENTS_APPROVE,
        )
        if agreement.status in {
            AgreementStatus.TERMINATED.value,
            AgreementStatus.EXPIRED.value,
        }:
            raise AgreementExpiredOrInactiveError(
                "Terminated or expired consignment agreements cannot be approved."
            )
        if agreement.status == AgreementStatus.ACTIVE.value:
            return self._to_response(agreement)

        store = self._session.get(Store, agreement.store_id)
        tz_name = store.timezone if store is not None else DEFAULT_BUSINESS_TIMEZONE
        today = get_business_today(tz_name)
        if agreement.effective_until is not None and agreement.effective_until < today:
            raise AgreementExpiredOrInactiveError(
                "Cannot approve a consignment agreement whose effective_until date has passed."
            )

        now = datetime.now(UTC)
        previous_status = agreement.status
        agreement.status = AgreementStatus.ACTIVE.value
        agreement.approved_by = actor.user_id
        agreement.approved_at = now
        agreement.updated_by = actor.user_id

        self._audit.record_event(
            store_id=agreement.store_id,
            actor_id=actor.user_id,
            action="consignment_agreement.approved",
            entity_type="consignment_agreement",
            entity_id=agreement.id,
            metadata={
                "supplier_id": str(agreement.supplier_id),
                "previous_status": previous_status,
                "new_status": agreement.status,
                "version": agreement.version,
            },
        )
        self._commit_with_audit()
        self._session.refresh(agreement)
        return self._to_response(agreement)

    def terminate_agreement(
        self,
        actor: AuthContext,
        agreement_id: uuid.UUID,
        payload: TerminateAgreementRequest,
    ) -> AgreementResponse:
        """Terminate an agreement cleanly while preserving all historical data."""
        agreement = self._get_authorized_agreement_for_manage(actor, agreement_id)
        if agreement.status == AgreementStatus.TERMINATED.value:
            return self._to_response(agreement)

        now = datetime.now(UTC)
        reason = clean_display_text(payload.reason, field_name="Reason", max_length=500)
        previous_status = agreement.status
        agreement.status = AgreementStatus.TERMINATED.value
        agreement.terminated_by = actor.user_id
        agreement.terminated_at = now
        agreement.termination_reason = reason
        agreement.updated_by = actor.user_id

        self._audit.record_event(
            store_id=agreement.store_id,
            actor_id=actor.user_id,
            action="consignment_agreement.terminated",
            entity_type="consignment_agreement",
            entity_id=agreement.id,
            metadata={
                "supplier_id": str(agreement.supplier_id),
                "previous_status": previous_status,
                "new_status": agreement.status,
                "reason": reason,
            },
        )
        self._commit_with_audit()
        self._session.refresh(agreement)
        return self._to_response(agreement)
