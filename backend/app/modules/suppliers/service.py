"""Supplier, SupplierProduct, Account Linkage, and Supplier QR business logic."""

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.security.dependencies import (
    AuthContext,
    assert_same_store,
    assert_store_parameter_matches_scope,
    assert_supplier_ownership,
)
from app.core.security.password import (
    hash_password,
    normalize_email,
    validate_password_policy,
)
from app.core.security.permissions import Permission, UserRole
from app.db.models.supplier import Supplier, SupplierQRIdentity
from app.db.models.supplier_product import SupplierProduct
from app.db.models.user import User
from app.integrations.supplier_qr.generator import (
    generate_qr_image_data_uri,
    generate_qr_svg,
    generate_supplier_qr_identifier,
)
from app.integrations.supplier_qr.validator import (
    SUPPLIER_QR_VERSION,
    build_supplier_qr_payload,
    mask_qr_code_id,
    parse_supplier_qr_payload,
)
from app.modules.audit.service import AuditService
from app.modules.products.exceptions import ProductNotFoundError
from app.modules.suppliers.activation_service import normalize_whatsapp_e164
from app.modules.suppliers.exceptions import (
    DuplicateSupplierCodeError,
    DuplicateSupplierProductError,
    InvalidSupplierDataError,
    RevokedSupplierQRError,
    SupplierAccountAlreadyLinkedError,
    SupplierInactiveError,
    SupplierNotFoundError,
    SupplierProductNotFoundError,
    SupplierQRNotFoundError,
)
from app.modules.suppliers.repository import SupplierRepository
from app.modules.suppliers.schemas import (
    AddSupplierProductRequest,
    CreateSupplierRequest,
    LinkSupplierAccountRequest,
    ScanSupplierQRResponse,
    SupplierAccountLinkResponse,
    SupplierListResponse,
    SupplierProductListResponse,
    SupplierProductResponse,
    SupplierQRResponse,
    SupplierResponse,
    SupplierSummaryResponse,
    UpdateSupplierRequest,
)
from app.modules.suppliers.validators import (
    MAX_ADDRESS_LENGTH,
    MAX_CONTACT_PERSON_LENGTH,
    MAX_LOCATION_LENGTH,
    MAX_SUPPLIER_NAME_LENGTH,
    CooperationStatus,
    RelationshipStatus,
    clean_display_text,
    clean_optional_supplier_text,
    normalize_catalog_text,
    validate_phone,
    validate_supplier_code,
)
from app.shared.exceptions.base import ConflictError, ForbiddenError


class SupplierService:
    """Service orchestrating suppliers, supplier-product links, QR identities & portal link."""

    def __init__(self, session: Session) -> None:
        self._session = session
        self._repo = SupplierRepository(session)
        self._audit = AuditService(session)

    def _flush_or_conflict(self, conflict_error: Exception) -> None:
        try:
            self._session.flush()
        except IntegrityError as exc:
            self._session.rollback()
            self._audit.discard_pending_events()
            raise conflict_error from exc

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
    def _build_whatsapp_web_url(phone_e164: str | None) -> str | None:
        if not phone_e164:
            return None
        digits = "".join(ch for ch in phone_e164 if ch.isdigit())
        return f"https://wa.me/{digits}" if digits else None

    @classmethod
    def _to_supplier_response(cls, supplier: Supplier) -> SupplierResponse:
        return SupplierResponse(
            id=supplier.id,
            store_id=supplier.store_id,
            user_id=supplier.user_id,
            supplier_code=supplier.supplier_code,
            name=supplier.name,
            contact_person=supplier.contact_person,
            phone=supplier.phone,
            email=supplier.email,
            address=supplier.address,
            business_location=supplier.business_location,
            cooperation_status=CooperationStatus(supplier.cooperation_status),
            qr_code_id=supplier.qr_code_id,
            qr_is_active=supplier.qr_is_active,
            whatsapp_phone_e164=supplier.whatsapp_phone_e164,
            whatsapp_phone_verified=supplier.whatsapp_phone_verified,
            whatsapp_verified_at=supplier.whatsapp_verified_at,
            whatsapp_web_url=cls._build_whatsapp_web_url(supplier.whatsapp_phone_e164),
            created_at=supplier.created_at,
            updated_at=supplier.updated_at,
            created_by=supplier.created_by,
            updated_by=supplier.updated_by,
        )

    @staticmethod
    def _to_supplier_product_response(link: SupplierProduct) -> SupplierProductResponse:
        return SupplierProductResponse(
            id=link.id,
            store_id=link.store_id,
            supplier_id=link.supplier_id,
            product_id=link.product_id,
            product_name=link.product.name,
            product_category=link.product.category,
            product_unit=link.product.unit,
            product_status=link.product.status,
            relationship_status=RelationshipStatus(link.relationship_status),
            notes=link.notes,
            created_at=link.created_at,
            updated_at=link.updated_at,
            created_by=link.created_by,
        )

    def _get_authorized_supplier_for_read(
        self,
        actor: AuthContext,
        supplier_id: uuid.UUID,
    ) -> Supplier:
        supplier = self._repo.get_by_id(supplier_id)
        if supplier is None:
            raise SupplierNotFoundError("Supplier was not found.")

        if actor.role == UserRole.SUPPLIER:
            assert_supplier_ownership(
                actor,
                resource_supplier_user_id=supplier.user_id,
                resource_supplier_id=supplier.id,
            )
            return supplier

        if not actor.has_permission(Permission.SUPPLIERS_READ):
            raise ForbiddenError("Insufficient permissions to view supplier records.")
        assert_same_store(actor, supplier.store_id)
        return supplier

    def _get_authorized_supplier_for_manage(
        self,
        actor: AuthContext,
        supplier_id: uuid.UUID,
        *,
        required_permission: Permission = Permission.SUPPLIERS_MANAGE,
    ) -> Supplier:
        if not actor.has_permission(required_permission):
            raise ForbiddenError("Insufficient permissions to manage supplier records.")
        supplier = self._repo.get_by_id(supplier_id)
        if supplier is None:
            raise SupplierNotFoundError("Supplier was not found.")
        assert_same_store(actor, supplier.store_id)
        return supplier

    def create_supplier(
        self,
        actor: AuthContext,
        payload: CreateSupplierRequest,
    ) -> SupplierResponse:
        """Register a new store-scoped supplier profile."""
        if not actor.has_permission(Permission.SUPPLIERS_MANAGE):
            raise ForbiddenError("Insufficient permissions to register suppliers.")
        store_id = assert_store_parameter_matches_scope(actor, payload.store_id)
        code = validate_supplier_code(payload.supplier_code)
        cleaned_name = clean_display_text(
            payload.name,
            field_name="Supplier name",
            max_length=MAX_SUPPLIER_NAME_LENGTH,
        )
        normalized_name = normalize_catalog_text(cleaned_name)
        contact_person = clean_optional_supplier_text(
            payload.contact_person,
            field_name="Contact person",
            max_length=MAX_CONTACT_PERSON_LENGTH,
        )
        phone = validate_phone(payload.phone)
        whatsapp_phone_e164 = (
            normalize_whatsapp_e164(payload.whatsapp_phone) if payload.whatsapp_phone else None
        )
        normalized_email = normalize_email(str(payload.email)) if payload.email else None
        address = clean_optional_supplier_text(
            payload.address,
            field_name="Address",
            max_length=MAX_ADDRESS_LENGTH,
        )
        business_location = clean_optional_supplier_text(
            payload.business_location,
            field_name="Business location",
            max_length=MAX_LOCATION_LENGTH,
        )

        if self._repo.get_by_supplier_code(store_id, code) is not None:
            raise DuplicateSupplierCodeError(
                f"Supplier code '{code}' already exists in this store."
            )
        if whatsapp_phone_e164 is not None:
            dup_wa = self._session.scalars(
                select(Supplier).where(
                    Supplier.store_id == store_id,
                    Supplier.whatsapp_phone_e164 == whatsapp_phone_e164,
                )
            ).first()
            if dup_wa is not None:
                raise ConflictError(
                    f"Nomor WhatsApp {whatsapp_phone_e164} sudah digunakan oleh mitra "
                    f"({dup_wa.name}).",
                    error_code="DUPLICATE_SUPPLIER_WHATSAPP",
                )

        now = datetime.now(UTC)
        wa_confirmed = bool(payload.confirm_whatsapp_phone and whatsapp_phone_e164 is not None)
        effective_phone = phone or whatsapp_phone_e164

        supplier = Supplier(
            store_id=store_id,
            supplier_code=code,
            name=cleaned_name,
            normalized_name=normalized_name,
            contact_person=contact_person,
            phone=effective_phone,
            whatsapp_phone_e164=whatsapp_phone_e164,
            whatsapp_phone_verified=wa_confirmed,
            whatsapp_verified_at=now if wa_confirmed else None,
            whatsapp_verified_by=actor.user_id if wa_confirmed else None,
            email=normalized_email,
            address=address,
            business_location=business_location,
            cooperation_status=payload.cooperation_status.value,
            qr_code_id=None,
            qr_is_active=True,
            created_by=actor.user_id,
            updated_by=actor.user_id,
        )
        self._session.add(supplier)
        self._flush_or_conflict(
            DuplicateSupplierCodeError(f"Supplier code '{code}' already exists in this store.")
        )

        self._audit.record_event(
            store_id=store_id,
            actor_id=actor.user_id,
            action="supplier.created",
            entity_type="supplier",
            entity_id=supplier.id,
            metadata={
                "supplier_id": str(supplier.id),
                "supplier_code": supplier.supplier_code,
                "name": supplier.name,
                "cooperation_status": supplier.cooperation_status,
                "whatsapp_phone_confirmed": wa_confirmed,
            },
        )
        self._commit_with_audit(
            conflict_error=DuplicateSupplierCodeError(
                f"Supplier code '{code}' already exists in this store."
            )
        )
        self._session.refresh(supplier)
        return self._to_supplier_response(supplier)

    def list_suppliers(
        self,
        actor: AuthContext,
        *,
        store_id_filter: uuid.UUID | None = None,
        search: str | None = None,
        cooperation_status: CooperationStatus | None = None,
        offset: int = 0,
        limit: int = 50,
    ) -> SupplierListResponse:
        """List store-scoped suppliers for authorized store staff."""
        effective_store_id = assert_store_parameter_matches_scope(actor, store_id_filter)
        norm_search = normalize_catalog_text(search) if search and search.strip() else None
        items, total = self._repo.list_suppliers(
            store_id=effective_store_id,
            normalized_search=norm_search,
            cooperation_status=cooperation_status,
            offset=offset,
            limit=limit,
        )
        return SupplierListResponse(
            items=[self._to_supplier_response(s) for s in items],
            total=total,
            offset=offset,
            limit=limit,
        )

    def get_supplier(self, actor: AuthContext, supplier_id: uuid.UUID) -> SupplierResponse:
        """Retrieve supplier details (store personnel in store, or linked supplier own profile)."""
        supplier = self._get_authorized_supplier_for_read(actor, supplier_id)
        return self._to_supplier_response(supplier)

    def get_my_supplier_profile(self, actor: AuthContext) -> SupplierResponse:
        """Retrieve the linked supplier profile for an authenticated `supplier` user."""
        if actor.role != UserRole.SUPPLIER or actor.supplier_id is None:
            raise ForbiddenError("Only linked supplier accounts may access supplier self-profile.")
        return self.get_supplier(actor, actor.supplier_id)

    def update_supplier(
        self,
        actor: AuthContext,
        supplier_id: uuid.UUID,
        payload: UpdateSupplierRequest,
    ) -> SupplierResponse:
        """Update permitted supplier fields while enforcing store ownership & auditability."""
        supplier = self._get_authorized_supplier_for_manage(actor, supplier_id)
        fields_set = payload.model_fields_set

        for required_field, label in (
            ("supplier_code", "Supplier code"),
            ("name", "Supplier name"),
            ("cooperation_status", "Cooperation status"),
        ):
            if required_field in fields_set and getattr(payload, required_field) is None:
                raise InvalidSupplierDataError(f"{label} cannot be null.")

        changed_fields: list[str] = []

        if "supplier_code" in fields_set and payload.supplier_code is not None:
            code = validate_supplier_code(payload.supplier_code)
            if code != supplier.supplier_code:
                existing = self._repo.get_by_supplier_code(supplier.store_id, code)
                if existing is not None and existing.id != supplier.id:
                    raise DuplicateSupplierCodeError(
                        f"Supplier code '{code}' already exists in this store."
                    )
                supplier.supplier_code = code
                changed_fields.append("supplier_code")

        if "name" in fields_set and payload.name is not None:
            cleaned_name = clean_display_text(
                payload.name,
                field_name="Supplier name",
                max_length=MAX_SUPPLIER_NAME_LENGTH,
            )
            if cleaned_name != supplier.name:
                supplier.name = cleaned_name
                supplier.normalized_name = normalize_catalog_text(cleaned_name)
                changed_fields.append("name")

        if "contact_person" in fields_set:
            new_contact = clean_optional_supplier_text(
                payload.contact_person,
                field_name="Contact person",
                max_length=MAX_CONTACT_PERSON_LENGTH,
            )
            if new_contact != supplier.contact_person:
                supplier.contact_person = new_contact
                changed_fields.append("contact_person")

        if "phone" in fields_set:
            new_phone = validate_phone(payload.phone)
            if new_phone != supplier.phone:
                supplier.phone = new_phone
                changed_fields.append("phone")

        if "whatsapp_phone" in fields_set:
            new_wa = (
                normalize_whatsapp_e164(payload.whatsapp_phone) if payload.whatsapp_phone else None
            )
            if new_wa is not None:
                dup_wa = self._session.scalars(
                    select(Supplier).where(
                        Supplier.store_id == supplier.store_id,
                        Supplier.whatsapp_phone_e164 == new_wa,
                        Supplier.id != supplier.id,
                    )
                ).first()
                if dup_wa is not None:
                    raise ConflictError(
                        f"Nomor WhatsApp {new_wa} sudah digunakan oleh mitra ({dup_wa.name}).",
                        error_code="DUPLICATE_SUPPLIER_WHATSAPP",
                    )
            if new_wa != supplier.whatsapp_phone_e164:
                supplier.whatsapp_phone_e164 = new_wa
                now = datetime.now(UTC)
                wa_confirmed = bool(payload.confirm_whatsapp_phone and new_wa is not None)
                supplier.whatsapp_phone_verified = wa_confirmed
                supplier.whatsapp_verified_at = now if wa_confirmed else None
                supplier.whatsapp_verified_by = actor.user_id if wa_confirmed else None
                changed_fields.append("whatsapp_phone_e164")
                if wa_confirmed:
                    changed_fields.append("whatsapp_phone_verified")
            elif (
                payload.confirm_whatsapp_phone is True
                and supplier.whatsapp_phone_e164 is not None
                and not supplier.whatsapp_phone_verified
            ):
                supplier.whatsapp_phone_verified = True
                supplier.whatsapp_verified_at = datetime.now(UTC)
                supplier.whatsapp_verified_by = actor.user_id
                changed_fields.append("whatsapp_phone_verified")
            elif payload.confirm_whatsapp_phone is False and supplier.whatsapp_phone_verified:
                supplier.whatsapp_phone_verified = False
                supplier.whatsapp_verified_at = None
                supplier.whatsapp_verified_by = None
                changed_fields.append("whatsapp_phone_verified")
        elif (
            "confirm_whatsapp_phone" in fields_set
            and payload.confirm_whatsapp_phone is not None
            and supplier.whatsapp_phone_e164 is not None
        ):
            if payload.confirm_whatsapp_phone and not supplier.whatsapp_phone_verified:
                supplier.whatsapp_phone_verified = True
                supplier.whatsapp_verified_at = datetime.now(UTC)
                supplier.whatsapp_verified_by = actor.user_id
                changed_fields.append("whatsapp_phone_verified")
            elif not payload.confirm_whatsapp_phone and supplier.whatsapp_phone_verified:
                supplier.whatsapp_phone_verified = False
                supplier.whatsapp_verified_at = None
                supplier.whatsapp_verified_by = None
                changed_fields.append("whatsapp_phone_verified")

        if "email" in fields_set:
            new_email = normalize_email(str(payload.email)) if payload.email else None
            if new_email != supplier.email:
                supplier.email = new_email
                changed_fields.append("email")

        if "address" in fields_set:
            new_address = clean_optional_supplier_text(
                payload.address,
                field_name="Address",
                max_length=MAX_ADDRESS_LENGTH,
            )
            if new_address != supplier.address:
                supplier.address = new_address
                changed_fields.append("address")

        if "business_location" in fields_set:
            new_loc = clean_optional_supplier_text(
                payload.business_location,
                field_name="Business location",
                max_length=MAX_LOCATION_LENGTH,
            )
            if new_loc != supplier.business_location:
                supplier.business_location = new_loc
                changed_fields.append("business_location")

        if (
            "cooperation_status" in fields_set
            and payload.cooperation_status is not None
            and payload.cooperation_status.value != supplier.cooperation_status
        ):
            supplier.cooperation_status = payload.cooperation_status.value
            changed_fields.append("cooperation_status")
            if supplier.cooperation_status == CooperationStatus.INACTIVE.value:
                # Same effect as /deactivate: an inactive supplier must not keep a live QR.
                active_qr = self._repo.get_active_qr_identity(supplier.id)
                if active_qr is not None:
                    active_qr.is_active = False
                    active_qr.revoked_at = datetime.now(UTC)
                    active_qr.revoked_by = actor.user_id
                    active_qr.revoked_reason = "supplier_deactivated"
                    supplier.qr_is_active = False
                    changed_fields.append("qr_revoked")

        if changed_fields:
            supplier.updated_by = actor.user_id
            # Log only field names (avoid logging raw PII contact fields in audit metadata)
            self._audit.record_event(
                store_id=supplier.store_id,
                actor_id=actor.user_id,
                action="supplier.updated",
                entity_type="supplier",
                entity_id=supplier.id,
                metadata={
                    "supplier_id": str(supplier.id),
                    "changed_fields": changed_fields,
                    "cooperation_status": supplier.cooperation_status,
                },
            )
            self._commit_with_audit(
                conflict_error=DuplicateSupplierCodeError(
                    "Supplier code already exists in this store."
                )
            )
            self._session.refresh(supplier)

        return self._to_supplier_response(supplier)

    def deactivate_supplier(
        self,
        actor: AuthContext,
        supplier_id: uuid.UUID,
    ) -> SupplierResponse:
        """Deactivate a supplier without deleting records; revokes active QR if present."""
        supplier = self._get_authorized_supplier_for_manage(actor, supplier_id)
        changed = False
        now = datetime.now(UTC)

        if supplier.cooperation_status != CooperationStatus.INACTIVE.value:
            previous_status = supplier.cooperation_status
            supplier.cooperation_status = CooperationStatus.INACTIVE.value
            supplier.updated_by = actor.user_id
            changed = True

            active_qr = self._repo.get_active_qr_identity(supplier.id)
            if active_qr is not None:
                active_qr.is_active = False
                active_qr.revoked_at = now
                active_qr.revoked_by = actor.user_id
                active_qr.revoked_reason = "supplier_deactivated"
                supplier.qr_is_active = False

            self._audit.record_event(
                store_id=supplier.store_id,
                actor_id=actor.user_id,
                action="supplier.deactivated",
                entity_type="supplier",
                entity_id=supplier.id,
                metadata={
                    "supplier_id": str(supplier.id),
                    "previous_status": previous_status,
                    "new_status": CooperationStatus.INACTIVE.value,
                },
            )

        if changed:
            self._commit_with_audit()
            self._session.refresh(supplier)

        return self._to_supplier_response(supplier)

    def link_supplier_account(
        self,
        actor: AuthContext,
        supplier_id: uuid.UUID,
        payload: LinkSupplierAccountRequest,
    ) -> SupplierAccountLinkResponse:
        """Link or provision a dedicated 1-to-1 `supplier` role login account cleanly."""
        if not actor.has_permission(Permission.USERS_MANAGE):
            raise ForbiddenError("Insufficient permissions to link or provision user accounts.")
        supplier = self._get_authorized_supplier_for_manage(actor, supplier_id)
        if supplier.cooperation_status != CooperationStatus.ACTIVE.value:
            raise SupplierInactiveError("Cannot link a login account to an inactive supplier.")
        if supplier.user_id is not None:
            raise SupplierAccountAlreadyLinkedError(
                "This supplier already has a linked portal user account."
            )

        linked_user: User
        if payload.existing_user_id is not None:
            if payload.email or payload.password or payload.full_name:
                raise InvalidSupplierDataError(
                    "Provide either existing_user_id or new account credentials, not both."
                )
            existing = self._repo.get_user_by_id(payload.existing_user_id)
            if existing is None:
                raise InvalidSupplierDataError("Target user account was not found.")
            if existing.role != UserRole.SUPPLIER.value:
                raise InvalidSupplierDataError("Linked account must have the 'supplier' role.")
            if existing.store_id is not None and existing.store_id != supplier.store_id:
                raise ForbiddenError("Cannot link a user account belonging to another store.")
            if not existing.is_active:
                raise InvalidSupplierDataError("Cannot link an inactive user account.")
            if self._repo.get_by_user_id(existing.id) is not None:
                raise SupplierAccountAlreadyLinkedError(
                    "Target user account is already linked to another supplier profile."
                )
            if existing.store_id is None:
                existing.store_id = supplier.store_id
            linked_user = existing
        else:
            if not payload.email or not payload.password or not payload.full_name:
                raise InvalidSupplierDataError(
                    "email, full_name, and password are required to create a supplier account."
                )
            validate_password_policy(payload.password)
            norm_email = normalize_email(str(payload.email))
            cleaned_name = clean_display_text(
                payload.full_name,
                field_name="Full name",
                max_length=255,
            )
            if self._repo.get_user_by_email(norm_email) is not None:
                raise ConflictError("An account with this email address already exists.")
            linked_user = User(
                store_id=supplier.store_id,
                email=norm_email,
                full_name=cleaned_name,
                password_hash=hash_password(payload.password),
                role=UserRole.SUPPLIER.value,
                is_active=True,
            )
            self._session.add(linked_user)
            self._flush_or_conflict(
                ConflictError("An account with this email address already exists.")
            )

        supplier.user_id = linked_user.id
        supplier.updated_by = actor.user_id
        self._audit.record_event(
            store_id=supplier.store_id,
            actor_id=actor.user_id,
            action="supplier.account_linked",
            entity_type="supplier",
            entity_id=supplier.id,
            metadata={
                "supplier_id": str(supplier.id),
                "linked_user_id": str(linked_user.id),
            },
        )
        self._commit_with_audit(
            conflict_error=SupplierAccountAlreadyLinkedError(
                "Supplier account linkage conflict detected."
            )
        )
        self._session.refresh(linked_user)
        return SupplierAccountLinkResponse(
            supplier_id=supplier.id,
            store_id=supplier.store_id,
            user_id=linked_user.id,
            email=linked_user.email,
            full_name=linked_user.full_name,
            role=linked_user.role,
            is_active=linked_user.is_active,
        )

    def add_supplier_product(
        self,
        actor: AuthContext,
        supplier_id: uuid.UUID,
        payload: AddSupplierProductRequest,
    ) -> SupplierProductResponse:
        """Associate an existing active store catalog product with an active store supplier."""
        supplier = self._get_authorized_supplier_for_manage(actor, supplier_id)
        if supplier.cooperation_status != CooperationStatus.ACTIVE.value:
            raise SupplierInactiveError(
                "Inactive or suspended suppliers cannot add catalog product links."
            )

        product = self._repo.get_product_by_id(payload.product_id)
        if product is None:
            raise ProductNotFoundError("Product was not found.")
        assert_same_store(actor, product.store_id)
        if product.status != "active":
            raise ConflictError("Inactive products cannot be linked for new consignment supply.")

        notes = clean_optional_supplier_text(
            payload.notes,
            field_name="Notes",
            max_length=255,
        )

        existing = self._repo.get_supplier_product(supplier.id, product.id)
        if existing is not None:
            if existing.relationship_status == RelationshipStatus.ACTIVE.value:
                raise DuplicateSupplierProductError(
                    "Product is already actively linked to this supplier."
                )
            existing.relationship_status = RelationshipStatus.ACTIVE.value
            if notes is not None:
                existing.notes = notes
            link = existing
        else:
            link = SupplierProduct(
                store_id=supplier.store_id,
                supplier_id=supplier.id,
                product_id=product.id,
                relationship_status=RelationshipStatus.ACTIVE.value,
                notes=notes,
                created_by=actor.user_id,
            )
            self._session.add(link)
            self._flush_or_conflict(
                DuplicateSupplierProductError(
                    "Product is already actively linked to this supplier."
                )
            )

        self._audit.record_event(
            store_id=supplier.store_id,
            actor_id=actor.user_id,
            action="supplier_product.linked",
            entity_type="supplier_product",
            entity_id=link.id,
            metadata={
                "supplier_id": str(supplier.id),
                "product_id": str(product.id),
            },
        )
        self._commit_with_audit(
            conflict_error=DuplicateSupplierProductError(
                "Product is already actively linked to this supplier."
            )
        )
        loaded = self._repo.get_supplier_product(supplier.id, product.id)
        assert loaded is not None
        return self._to_supplier_product_response(loaded)

    def list_supplier_products(
        self,
        actor: AuthContext,
        supplier_id: uuid.UUID,
        *,
        include_inactive: bool = False,
    ) -> SupplierProductListResponse:
        """List products supplied by the supplier (authorized store staff or linked supplier)."""
        supplier = self._get_authorized_supplier_for_read(actor, supplier_id)
        active_only = True if actor.role == UserRole.SUPPLIER else not include_inactive
        links = self._repo.list_supplier_products(supplier.id, active_only=active_only)
        return SupplierProductListResponse(
            supplier_id=supplier.id,
            items=[self._to_supplier_product_response(link) for link in links],
            total=len(links),
        )

    def deactivate_supplier_product(
        self,
        actor: AuthContext,
        supplier_id: uuid.UUID,
        product_id: uuid.UUID,
    ) -> SupplierProductResponse:
        """Softly deactivate a supplier-product relationship preserving receipt references."""
        supplier = self._get_authorized_supplier_for_manage(actor, supplier_id)
        link = self._repo.get_supplier_product(supplier.id, product_id)
        if link is None:
            raise SupplierProductNotFoundError("Supplier-product relationship was not found.")

        if link.relationship_status != RelationshipStatus.INACTIVE.value:
            link.relationship_status = RelationshipStatus.INACTIVE.value
            self._audit.record_event(
                store_id=supplier.store_id,
                actor_id=actor.user_id,
                action="supplier_product.deactivated",
                entity_type="supplier_product",
                entity_id=link.id,
                metadata={
                    "supplier_id": str(supplier.id),
                    "product_id": str(product_id),
                },
            )
            self._commit_with_audit()
            loaded = self._repo.get_supplier_product(supplier.id, product_id)
            assert loaded is not None
            return self._to_supplier_product_response(loaded)

        return self._to_supplier_product_response(link)

    def _build_qr_response(
        self,
        supplier: Supplier,
        identity: SupplierQRIdentity,
    ) -> SupplierQRResponse:
        payload = build_supplier_qr_payload(
            identity.qr_code_id,
            version=identity.payload_version,
        )
        return SupplierQRResponse(
            supplier_id=supplier.id,
            store_id=supplier.store_id,
            supplier_code=supplier.supplier_code,
            supplier_name=supplier.name,
            qr_code_id=identity.qr_code_id,
            payload=payload,
            payload_version=identity.payload_version,
            is_active=identity.is_active and supplier.qr_is_active,
            issued_at=identity.issued_at,
            svg_image=generate_qr_svg(identity.qr_code_id, version=identity.payload_version),
            png_data_uri=generate_qr_image_data_uri(
                identity.qr_code_id, version=identity.payload_version
            ),
        )

    def generate_qr(
        self,
        actor: AuthContext,
        supplier_id: uuid.UUID,
        *,
        force_regenerate: bool = False,
    ) -> SupplierQRResponse:
        """Generate (or explicitly regenerate) a unique opaque QR identity for a supplier."""
        supplier = self._get_authorized_supplier_for_manage(
            actor,
            supplier_id,
            required_permission=Permission.SUPPLIERS_QR_GENERATE,
        )
        if supplier.cooperation_status != CooperationStatus.ACTIVE.value:
            raise SupplierInactiveError("Cannot generate QR identity for an inactive supplier.")

        active_qr = self._repo.get_active_qr_identity(supplier.id)
        if active_qr is not None and not force_regenerate:
            return self._build_qr_response(supplier, active_qr)

        now = datetime.now(UTC)
        was_regenerated = active_qr is not None or supplier.qr_code_id is not None
        if active_qr is not None:
            active_qr.is_active = False
            active_qr.revoked_at = now
            active_qr.revoked_by = actor.user_id
            active_qr.revoked_reason = "regenerated"
            # Flush the deactivation first so the single-active-QR partial unique index
            # is never violated by the replacement insert.
            self._session.flush()

        new_qr_code_id = generate_supplier_qr_identifier()
        new_identity = SupplierQRIdentity(
            store_id=supplier.store_id,
            supplier_id=supplier.id,
            qr_code_id=new_qr_code_id,
            payload_version=SUPPLIER_QR_VERSION,
            is_active=True,
            issued_at=now,
            issued_by=actor.user_id,
        )
        self._session.add(new_identity)
        supplier.qr_code_id = new_qr_code_id
        supplier.qr_is_active = True
        supplier.updated_by = actor.user_id
        self._flush_or_conflict(
            ConflictError("Supplier QR identity was modified concurrently. Please retry.")
        )

        audit_meta: dict[str, Any] = {
            "supplier_id": str(supplier.id),
            "qr_identity_id": str(new_identity.id),
            "qr_id_masked": mask_qr_code_id(new_qr_code_id),
        }
        if active_qr is not None:
            audit_meta["replaced_qr_identity_id"] = str(active_qr.id)

        self._audit.record_event(
            store_id=supplier.store_id,
            actor_id=actor.user_id,
            action="supplier.qr_regenerated" if was_regenerated else "supplier.qr_generated",
            entity_type="supplier_qr",
            entity_id=new_identity.id,
            metadata=audit_meta,
        )
        self._commit_with_audit()
        self._session.refresh(new_identity)
        return self._build_qr_response(supplier, new_identity)

    def get_qr(self, actor: AuthContext, supplier_id: uuid.UUID) -> SupplierQRResponse:
        """Retrieve the active QR representation for an authorized store user or linked supplier."""
        supplier = self._get_authorized_supplier_for_read(actor, supplier_id)
        if supplier.qr_code_id is None:
            raise SupplierQRNotFoundError("No QR identity has been generated for this supplier.")
        active_qr = self._repo.get_active_qr_identity(supplier.id)
        if active_qr is None or not supplier.qr_is_active:
            raise RevokedSupplierQRError(
                "The supplier QR identity has been revoked or deactivated."
            )
        return self._build_qr_response(supplier, active_qr)

    def revoke_qr(
        self,
        actor: AuthContext,
        supplier_id: uuid.UUID,
        *,
        reason: str = "revoked_by_store",
    ) -> SupplierResponse:
        """Revoke a supplier's active QR identity so it can no longer be scanned."""
        supplier = self._get_authorized_supplier_for_manage(
            actor,
            supplier_id,
            required_permission=Permission.SUPPLIERS_QR_REVOKE,
        )
        active_qr = self._repo.get_active_qr_identity(supplier.id)
        if active_qr is None and not supplier.qr_is_active:
            raise RevokedSupplierQRError("Supplier QR identity is already revoked.")
        if active_qr is None:
            raise SupplierQRNotFoundError("No active QR identity exists for this supplier.")

        now = datetime.now(UTC)
        cleaned_reason = clean_display_text(reason, field_name="Reason", max_length=64)
        active_qr.is_active = False
        active_qr.revoked_at = now
        active_qr.revoked_by = actor.user_id
        active_qr.revoked_reason = cleaned_reason
        supplier.qr_is_active = False
        supplier.updated_by = actor.user_id

        self._audit.record_event(
            store_id=supplier.store_id,
            actor_id=actor.user_id,
            action="supplier.qr_revoked",
            entity_type="supplier_qr",
            entity_id=active_qr.id,
            metadata={
                "supplier_id": str(supplier.id),
                "qr_identity_id": str(active_qr.id),
                "qr_id_masked": mask_qr_code_id(active_qr.qr_code_id),
                "reason": cleaned_reason,
            },
        )
        self._commit_with_audit()
        self._session.refresh(supplier)
        return self._to_supplier_response(supplier)

    def scan_qr(self, actor: AuthContext, *, raw_payload: str) -> ScanSupplierQRResponse:
        """Validate a scanned Supplier QR payload and resolve non-sensitive store supplier."""
        if not actor.has_permission(Permission.SUPPLIERS_QR_SCAN):
            raise ForbiddenError("Insufficient permissions to scan Supplier QR codes.")
        parsed = parse_supplier_qr_payload(raw_payload)
        qr_identity = self._repo.get_qr_identity_by_code(parsed.qr_code_id)
        if qr_identity is None:
            raise SupplierQRNotFoundError("Scanned Supplier QR identity was not found.")

        # Cross-store lookups are indistinguishable from unknown identifiers (no existence oracle).
        if actor.store_id is None or qr_identity.store_id != actor.store_id:
            raise SupplierQRNotFoundError("Scanned Supplier QR identity was not found.")

        if not qr_identity.is_active or qr_identity.revoked_at is not None:
            raise RevokedSupplierQRError(
                "Scanned Supplier QR code has been revoked and cannot be used."
            )

        supplier = self._repo.get_by_id(qr_identity.supplier_id)
        if supplier is None:
            raise SupplierNotFoundError("Supplier associated with QR identity was not found.")
        if not supplier.qr_is_active or supplier.qr_code_id != qr_identity.qr_code_id:
            raise RevokedSupplierQRError(
                "Scanned Supplier QR code is no longer active for this supplier."
            )
        if supplier.cooperation_status != CooperationStatus.ACTIVE.value:
            raise SupplierInactiveError(
                "Supplier is inactive or suspended and cannot be used for new transactions."
            )

        return ScanSupplierQRResponse(
            valid=True,
            payload_version=parsed.version,
            supplier=SupplierSummaryResponse(
                id=supplier.id,
                store_id=supplier.store_id,
                supplier_code=supplier.supplier_code,
                name=supplier.name,
                cooperation_status=CooperationStatus(supplier.cooperation_status),
                qr_is_active=supplier.qr_is_active,
            ),
        )
