"""Unique 6-character UMKM Store Partner Token & Optional Supplier Multi-UMKM Join Service."""

from __future__ import annotations

import re
import secrets
import uuid
from datetime import UTC, datetime

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config.settings import Settings
from app.core.security.dependencies import AuthContext, assert_store_parameter_matches_scope
from app.core.security.permissions import Permission, UserRole
from app.core.security.tokens import create_access_token, ensure_utc
from app.db.models.store import Store
from app.db.models.supplier import Supplier
from app.db.models.user import User
from app.modules.audit.service import AuditService
from app.modules.products.validators import clean_display_text, normalize_catalog_text
from app.modules.suppliers.activation_service import normalize_whatsapp_e164
from app.modules.suppliers.validators import CooperationStatus
from app.shared.exceptions.base import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
    ValidationAppError,
)

PARTNER_TOKEN_LENGTH = 6
# Exclude visually ambiguous glyphs (0/O, 1/I/L) for clean human entry
_TOKEN_LETTERS = "ABCDEFGHJKMNPQRSTUVWXYZ"
_TOKEN_DIGITS = "23456789"
_TOKEN_ALPHABET = _TOKEN_LETTERS + _TOKEN_DIGITS
_PARTNER_TOKEN_RE = re.compile(r"^[A-Z0-9]{6}$")
_SYS_RNG = secrets.SystemRandom()


def generate_partner_token() -> str:
    """Generate a cryptographically random 6-char uppercase mix of letters and digits."""
    # Guarantee a balanced mix of letters + digits (3 letters + 3 digits, securely shuffled)
    chars = [_SYS_RNG.choice(_TOKEN_LETTERS) for _ in range(3)] + [
        _SYS_RNG.choice(_TOKEN_DIGITS) for _ in range(3)
    ]
    _SYS_RNG.shuffle(chars)
    return "".join(chars)


def normalize_partner_token(raw: str) -> str:
    """Clean and validate a 6-character alphanumeric UMKM partner token."""
    cleaned = re.sub(r"[\s\-]+", "", (raw or "").strip()).upper()
    if not _PARTNER_TOKEN_RE.fullmatch(cleaned):
        raise ValidationAppError("Token Mitra UMKM harus berupa gabungan 6 huruf dan angka.")
    return cleaned


def generate_unique_store_partner_token(
    session: Session,
    *,
    exclude: str | None = None,
    max_attempts: int = 32,
) -> str:
    """Produce a unique 6-character partner token not currently assigned to any Store."""
    for _ in range(max_attempts):
        candidate = generate_partner_token()
        if exclude and candidate == exclude:
            continue
        exists = session.scalar(select(Store.id).where(Store.partner_token == candidate))
        if exists is None:
            return candidate
    raise ConflictError("Gagal menghasilkan token unik. Silakan coba lagi.")


def _generate_supplier_code_for_join(session: Session, store_id: uuid.UUID) -> str:
    """Generate a unique store-scoped supplier code for a self-joined supplier."""
    for _ in range(20):
        suffix = "".join(_SYS_RNG.choice(_TOKEN_ALPHABET) for _ in range(4))
        code = f"SUP-{suffix}"
        exists = session.scalar(
            select(Supplier.id).where(
                Supplier.store_id == store_id,
                Supplier.supplier_code == code,
            )
        )
        if exists is None:
            return code
    return f"SUP-{uuid.uuid4().hex[:6].upper()}"


# ---- Pydantic Schemas ----


class StorePartnerTokenResponse(BaseModel):
    """Current 6-character unique UMKM Partner Token for supplier self-connection."""

    store_id: uuid.UUID
    store_name: str
    partner_token: str
    partner_token_updated_at: datetime | None = None


class SupplierPartnerItem(BaseModel):
    """Summary of one UMKM store connected to the authenticated supplier account."""

    supplier_id: uuid.UUID
    store_id: uuid.UUID
    store_name: str
    supplier_code: str
    supplier_name: str
    cooperation_status: CooperationStatus
    is_active_workspace: bool


class SupplierPartnerListResponse(BaseModel):
    """List of all Mitra UMKM stores linked to the authenticated supplier."""

    active_store_id: uuid.UUID | None
    items: list[SupplierPartnerItem]
    total: int


class JoinUmkmPartnerRequest(BaseModel):
    """Optional supplier request to connect to a Mitra UMKM store via its 6-char token."""

    model_config = ConfigDict(extra="forbid")

    partner_token: str = Field(min_length=6, max_length=16)
    supplier_name: str | None = Field(default=None, min_length=1, max_length=200)
    whatsapp_phone: str | None = Field(default=None, max_length=32)
    switch_now: bool = True


class JoinUmkmPartnerResponse(BaseModel):
    """Result of connecting a supplier to a Mitra UMKM store via partner token."""

    joined_partner: SupplierPartnerItem
    active_store_id: uuid.UUID | None
    access_token: str | None = None
    expires_in: int | None = None
    partners: list[SupplierPartnerItem]


class SwitchUmkmPartnerRequest(BaseModel):
    """Switch the authenticated supplier's active portal workspace to another linked UMKM store."""

    model_config = ConfigDict(extra="forbid")

    store_id: uuid.UUID


class SwitchUmkmPartnerResponse(BaseModel):
    """Result of switching active UMKM store context for a supplier."""

    active_store_id: uuid.UUID
    active_supplier_id: uuid.UUID
    access_token: str
    expires_in: int
    partners: list[SupplierPartnerItem]


# ---- Service ----


class StorePartnerTokenService:
    """Manages store 6-char UMKM partner tokens and optional supplier multi-UMKM joining."""

    def __init__(self, session: Session) -> None:
        self._session = session
        self._audit = AuditService(session)

    def get_or_create_store_token(
        self,
        actor: AuthContext,
        *,
        store_id: uuid.UUID | None = None,
    ) -> StorePartnerTokenResponse:
        """Return the store's unique 6-char token, auto-generating one on first access."""
        scoped_store_id = assert_store_parameter_matches_scope(actor, store_id)
        store = self._session.get(Store, scoped_store_id)
        if store is None:
            raise NotFoundError("Toko UMKM tidak ditemukan.")

        if not store.partner_token:
            store.partner_token = generate_unique_store_partner_token(self._session)
            store.partner_token_updated_at = datetime.now(UTC)
            self._session.commit()
            self._session.refresh(store)

        return StorePartnerTokenResponse(
            store_id=store.id,
            store_name=store.name,
            partner_token=store.partner_token,
            partner_token_updated_at=(
                ensure_utc(store.partner_token_updated_at)
                if store.partner_token_updated_at
                else None
            ),
        )

    def refresh_store_token(
        self,
        actor: AuthContext,
        *,
        store_id: uuid.UUID | None = None,
    ) -> StorePartnerTokenResponse:
        """Regenerate a fresh unique 6-char token for the UMKM store, invalidating the old one."""
        if not (
            actor.has_permission(Permission.SETTINGS_MANAGE)
            or actor.has_permission(Permission.SUPPLIERS_MANAGE)
        ):
            raise ForbiddenError("Anda tidak memiliki izin memperbarui token mitra UMKM.")

        scoped_store_id = assert_store_parameter_matches_scope(actor, store_id)
        store = self._session.get(Store, scoped_store_id)
        if store is None:
            raise NotFoundError("Toko UMKM tidak ditemukan.")

        previous_token = store.partner_token
        new_token = generate_unique_store_partner_token(self._session, exclude=previous_token)
        now = datetime.now(UTC)
        store.partner_token = new_token
        store.partner_token_updated_at = now

        self._audit.record_event(
            store_id=store.id,
            actor_id=actor.user_id,
            actor_role=actor.role.value,
            action="store.partner_token_refreshed",
            entity_type="store",
            entity_id=store.id,
            metadata={
                "had_previous_token": bool(previous_token),
                "token_preview": f"{new_token[:2]}****",
            },
        )
        self._session.commit()
        self._audit.emit_committed_events()
        self._session.refresh(store)

        return StorePartnerTokenResponse(
            store_id=store.id,
            store_name=store.name,
            partner_token=store.partner_token or new_token,
            partner_token_updated_at=ensure_utc(now),
        )

    def _build_partner_list(
        self,
        user_id: uuid.UUID,
        active_store_id: uuid.UUID | None,
    ) -> list[SupplierPartnerItem]:
        rows = self._session.execute(
            select(Supplier, Store)
            .join(Store, Store.id == Supplier.store_id)
            .where(
                Supplier.user_id == user_id,
                Store.status == "active",
            )
            .order_by(Supplier.created_at.asc())
        ).all()
        return [
            SupplierPartnerItem(
                supplier_id=sup.id,
                store_id=st.id,
                store_name=st.name,
                supplier_code=sup.supplier_code,
                supplier_name=sup.name,
                cooperation_status=CooperationStatus(sup.cooperation_status),
                is_active_workspace=(st.id == active_store_id),
            )
            for sup, st in rows
        ]

    def list_my_partners(self, actor: AuthContext) -> SupplierPartnerListResponse:
        """List all UMKM partner stores connected to the authenticated supplier account."""
        if actor.role != UserRole.SUPPLIER:
            raise ForbiddenError("Hanya akun pemasok yang dapat melihat daftar mitra UMKM.")
        user = self._session.get(User, actor.user_id)
        if user is None:
            raise NotFoundError("Akun pemasok tidak ditemukan.")
        active_store_id = user.store_id or actor.store_id
        items = self._build_partner_list(actor.user_id, active_store_id)
        return SupplierPartnerListResponse(
            active_store_id=active_store_id,
            items=items,
            total=len(items),
        )

    def join_partner_by_token(
        self,
        actor: AuthContext,
        payload: JoinUmkmPartnerRequest,
        *,
        settings: Settings,
    ) -> JoinUmkmPartnerResponse:
        """Connect the authenticated supplier account to a Mitra UMKM using its 6-char token."""
        if actor.role != UserRole.SUPPLIER:
            raise ForbiddenError("Fitur tambah mitra UMKM hanya tersedia untuk akun Pemasok.")

        user = self._session.get(User, actor.user_id)
        if user is None or not user.is_active:
            raise ForbiddenError("Akun pemasok tidak aktif.")

        normalized_token = normalize_partner_token(payload.partner_token)
        target_store = self._session.scalar(
            select(Store).where(
                Store.partner_token == normalized_token,
                Store.status == "active",
            )
        )
        if target_store is None:
            raise NotFoundError(
                "Token Mitra UMKM tidak ditemukan atau sudah diperbarui.",
                error_code="PARTNER_TOKEN_NOT_FOUND",
            )

        existing_link = self._session.scalar(
            select(Supplier).where(
                Supplier.store_id == target_store.id,
                Supplier.user_id == actor.user_id,
            )
        )
        if existing_link is not None:
            raise ConflictError(
                f"Anda sudah terhubung dengan {target_store.name}.",
                error_code="ALREADY_CONNECTED_TO_STORE",
            )

        # Reuse existing supplier profile details when available
        template_profile = self._session.scalar(
            select(Supplier)
            .where(Supplier.user_id == actor.user_id)
            .order_by(Supplier.created_at.asc())
        )
        raw_name = (
            payload.supplier_name
            or (template_profile.name if template_profile else None)
            or user.full_name
        )
        cleaned_name = clean_display_text(raw_name, field_name="Nama pemasok", max_length=200)
        wa_e164 = (
            normalize_whatsapp_e164(payload.whatsapp_phone)
            if payload.whatsapp_phone
            else (template_profile.whatsapp_phone_e164 if template_profile else None)
        )
        # Avoid colliding with another supplier's unique WA number inside the target store
        if wa_e164 is not None:
            dup_wa = self._session.scalar(
                select(Supplier.id).where(
                    Supplier.store_id == target_store.id,
                    Supplier.whatsapp_phone_e164 == wa_e164,
                )
            )
            if dup_wa is not None:
                wa_e164 = None

        supplier_code = _generate_supplier_code_for_join(self._session, target_store.id)
        now = datetime.now(UTC)
        new_supplier = Supplier(
            store_id=target_store.id,
            user_id=actor.user_id,
            supplier_code=supplier_code,
            name=cleaned_name,
            normalized_name=normalize_catalog_text(cleaned_name),
            contact_person=(
                template_profile.contact_person if template_profile else user.full_name
            ),
            phone=(template_profile.phone if template_profile else wa_e164),
            whatsapp_phone_e164=wa_e164,
            whatsapp_phone_verified=bool(wa_e164),
            whatsapp_verified_at=now if wa_e164 else None,
            email=user.email,
            address=template_profile.address if template_profile else None,
            business_location=template_profile.business_location if template_profile else None,
            cooperation_status=CooperationStatus.ACTIVE.value,
            qr_code_id=None,
            qr_is_active=True,
            created_by=actor.user_id,
            updated_by=actor.user_id,
        )
        self._session.add(new_supplier)

        should_switch = bool(payload.switch_now or user.store_id is None)
        if should_switch:
            user.store_id = target_store.id

        try:
            self._session.flush()
        except IntegrityError as exc:
            self._session.rollback()
            raise ConflictError(
                "Anda sudah terhubung dengan mitra UMKM ini.",
                error_code="ALREADY_CONNECTED_TO_STORE",
            ) from exc

        self._audit.record_event(
            store_id=target_store.id,
            actor_id=actor.user_id,
            actor_role=actor.role.value,
            action="supplier.joined_via_partner_token",
            entity_type="supplier",
            entity_id=new_supplier.id,
            metadata={
                "supplier_code": new_supplier.supplier_code,
                "switched_workspace": should_switch,
            },
        )
        self._session.commit()
        self._audit.emit_committed_events()
        self._session.refresh(new_supplier)

        active_store_id = user.store_id
        new_access_token: str | None = None
        expires_in: int | None = None
        if should_switch:
            new_access_token, expires_in = create_access_token(
                user_id=actor.user_id,
                session_id=actor.session_id,
                role=UserRole.SUPPLIER,
                store_id=target_store.id,
                settings=settings,
            )

        partners = self._build_partner_list(actor.user_id, active_store_id)
        joined_item = next(
            (p for p in partners if p.supplier_id == new_supplier.id),
            SupplierPartnerItem(
                supplier_id=new_supplier.id,
                store_id=target_store.id,
                store_name=target_store.name,
                supplier_code=new_supplier.supplier_code,
                supplier_name=new_supplier.name,
                cooperation_status=CooperationStatus.ACTIVE,
                is_active_workspace=(active_store_id == target_store.id),
            ),
        )
        return JoinUmkmPartnerResponse(
            joined_partner=joined_item,
            active_store_id=active_store_id,
            access_token=new_access_token,
            expires_in=expires_in,
            partners=partners,
        )

    def switch_active_partner(
        self,
        actor: AuthContext,
        target_store_id: uuid.UUID,
        *,
        settings: Settings,
    ) -> SwitchUmkmPartnerResponse:
        """Switch active UMKM store workspace for a supplier linked to multiple stores."""
        if actor.role != UserRole.SUPPLIER:
            raise ForbiddenError("Hanya akun pemasok yang dapat berpindah mitra UMKM.")

        row = self._session.execute(
            select(Supplier, Store)
            .join(Store, Store.id == Supplier.store_id)
            .where(
                Supplier.user_id == actor.user_id,
                Supplier.store_id == target_store_id,
                Store.status == "active",
            )
        ).first()
        if row is None:
            raise NotFoundError("Mitra UMKM tersebut tidak terhubung dengan akun Anda.")

        supplier, store = row
        user = self._session.get(User, actor.user_id)
        if user is None:
            raise NotFoundError("Akun pemasok tidak ditemukan.")

        user.store_id = store.id
        self._session.commit()

        new_access_token, expires_in = create_access_token(
            user_id=actor.user_id,
            session_id=actor.session_id,
            role=UserRole.SUPPLIER,
            store_id=store.id,
            settings=settings,
        )
        partners = self._build_partner_list(actor.user_id, store.id)
        return SwitchUmkmPartnerResponse(
            active_store_id=store.id,
            active_supplier_id=supplier.id,
            access_token=new_access_token,
            expires_in=expires_in,
            partners=partners,
        )
