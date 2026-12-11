"""Invite-only Supplier Activation QR & WhatsApp sender verification service."""

from __future__ import annotations

import re
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config.settings import Settings
from app.core.security.dependencies import AuthContext, assert_same_store
from app.core.security.password import normalize_email
from app.core.security.permissions import Permission
from app.core.security.tokens import ensure_utc, hash_refresh_token
from app.db.models.store import Store
from app.db.models.supplier import Supplier, SupplierActivationInvitation
from app.integrations.qr.codes import (
    InvalidQRPayloadError,
    build_activation_qr_payload,
    generate_activation_token,
    generate_qr_image_data_uri,
    generate_qr_svg,
    mask_qr_code_id,
    parse_activation_qr_payload,
)
from app.modules.audit.service import AuditService
from app.modules.suppliers.activation_schemas import (
    ActivationInvitationListResponse,
    ActivationInvitationResponse,
    CreateActivationInvitationRequest,
    PublicActivationResolveResponse,
    RevokeActivationInvitationRequest,
    VerifySupplierWhatsAppRequest,
    VerifySupplierWhatsAppResponse,
)
from app.modules.suppliers.exceptions import (
    InvalidSupplierDataError,
    SupplierInactiveError,
    SupplierNotFoundError,
)
from app.shared.exceptions.base import ConflictError, ForbiddenError, NotFoundError

_E164_DIGITS_RE = re.compile(r"^[1-9][0-9]{7,14}$")


def normalize_whatsapp_e164(raw_phone: str | None) -> str | None:
    """Normalize Indonesian/international phone inputs into strict `+<digits>` E.164."""
    if raw_phone is None:
        return None
    stripped = raw_phone.strip()
    if not stripped:
        return None
    cleaned = re.sub(r"[\s\-().]+", "", stripped)
    if cleaned.startswith("00"):
        cleaned = "+" + cleaned[2:]
    if cleaned.startswith("+"):
        digits = cleaned[1:]
    elif cleaned.startswith("08") or (cleaned.startswith("0") and len(cleaned) >= 9):
        digits = "62" + cleaned[1:]
    else:
        digits = cleaned

    if not _E164_DIGITS_RE.fullmatch(digits):
        raise InvalidSupplierDataError(
            "Format nomor WhatsApp tidak valid. Gunakan format +628... atau 08..."
        )
    return f"+{digits}"


class SupplierActivationService:
    """Service managing single-use Supplier Activation invitations & verified WA numbers."""

    def __init__(self, session: Session, settings: Settings) -> None:
        self._session = session
        self._settings = settings
        self._audit = AuditService(session)

    def _get_supplier_for_manage(self, actor: AuthContext, supplier_id: uuid.UUID) -> Supplier:
        if not actor.has_permission(Permission.SUPPLIERS_MANAGE):
            raise ForbiddenError(
                "Hanya Pemilik Toko atau Admin yang dapat mengelola undangan supplier."
            )
        supplier = self._session.get(Supplier, supplier_id)
        if supplier is None:
            raise SupplierNotFoundError("Profil mitra supplier tidak ditemukan.")
        assert_same_store(actor, supplier.store_id)
        return supplier

    @staticmethod
    def _effective_status(inv: SupplierActivationInvitation, now: datetime) -> str:
        if inv.status == "pending" and ensure_utc(inv.expires_at) <= now:
            return "expired"
        return inv.status

    @classmethod
    def _to_response(
        cls,
        inv: SupplierActivationInvitation,
        *,
        now: datetime,
        raw_token: str | None = None,
        app_base_url: str | None = None,
    ) -> ActivationInvitationResponse:
        status_val = cls._effective_status(inv, now)
        payload_str = build_activation_qr_payload(raw_token) if raw_token else None
        activation_url = (
            f"{app_base_url.rstrip('/')}/supplier-portal/activate?token={raw_token}"
            if raw_token and app_base_url
            else None
        )
        return ActivationInvitationResponse(
            id=inv.id,
            supplier_id=inv.supplier_id,
            store_id=inv.store_id,
            status=status_val,  # type: ignore[arg-type]
            token_preview=inv.token_preview,
            invited_email=inv.invited_email,
            invited_whatsapp_e164=inv.invited_whatsapp_e164,
            expires_at=ensure_utc(inv.expires_at),
            used_at=ensure_utc(inv.used_at) if inv.used_at else None,
            revoked_at=ensure_utc(inv.revoked_at) if inv.revoked_at else None,
            revoke_reason=inv.revoke_reason,
            created_at=ensure_utc(inv.created_at),
            notes=inv.notes,
            activation_payload=payload_str,
            activation_url=activation_url,
            svg_image=(
                generate_qr_svg(raw_token, kind="supplier_activation") if raw_token else None
            ),
            png_data_uri=(
                generate_qr_image_data_uri(raw_token, kind="supplier_activation")
                if raw_token
                else None
            ),
        )

    def create_invitation(
        self,
        actor: AuthContext,
        supplier_id: uuid.UUID,
        payload: CreateActivationInvitationRequest,
    ) -> ActivationInvitationResponse:
        """Issue a new single-use expiring Supplier Activation QR and revoke prior pending ones."""
        supplier = self._get_supplier_for_manage(actor, supplier_id)
        if supplier.cooperation_status != "active":
            raise SupplierInactiveError(
                "Supplier sedang nonaktif/ditangguhkan dan tidak dapat menerima undangan aktivasi."
            )
        if supplier.user_id is not None:
            raise ConflictError(
                "Mitra pemasok ini sudah memiliki akun portal yang aktif.",
                error_code="SUPPLIER_ALREADY_LINKED",
            )

        now = datetime.now(UTC)
        invited_email = (
            normalize_email(str(payload.invited_email)) if payload.invited_email else None
        )
        invited_wa = (
            normalize_whatsapp_e164(payload.invited_whatsapp_phone)
            if payload.invited_whatsapp_phone
            else supplier.whatsapp_phone_e164
        )

        # Revoke any previously pending invitations so only one activation token is live
        prior_pending = list(
            self._session.scalars(
                select(SupplierActivationInvitation).where(
                    SupplierActivationInvitation.supplier_id == supplier.id,
                    SupplierActivationInvitation.status == "pending",
                )
            ).all()
        )
        for old_inv in prior_pending:
            old_inv.status = "revoked"
            old_inv.revoked_at = now
            old_inv.revoked_by = actor.user_id
            old_inv.revoke_reason = "replaced_by_new_invitation"

        raw_token = generate_activation_token()
        ttl_hours = payload.expires_in_hours or self._settings.supplier_activation_default_ttl_hours
        inv = SupplierActivationInvitation(
            store_id=supplier.store_id,
            supplier_id=supplier.id,
            token_hash=hash_refresh_token(raw_token),
            token_preview=mask_qr_code_id(raw_token) or "***",
            invited_email=invited_email
            or (normalize_email(supplier.email) if supplier.email else None),
            invited_whatsapp_e164=invited_wa,
            status="pending",
            expires_at=now + timedelta(hours=ttl_hours),
            created_by=actor.user_id,
            notes=payload.notes.strip() if payload.notes and payload.notes.strip() else None,
        )
        self._session.add(inv)
        self._session.flush()

        self._audit.record_event(
            store_id=supplier.store_id,
            actor_id=actor.user_id,
            action="supplier.activation_invitation_created",
            entity_type="supplier",
            entity_id=supplier.id,
            metadata={
                "invitation_id": str(inv.id),
                "token_preview": inv.token_preview,
                "expires_at": inv.expires_at.isoformat(),
                "has_email_restriction": bool(inv.invited_email),
            },
        )
        self._session.commit()
        self._audit.emit_committed_events()
        self._session.refresh(inv)
        return self._to_response(
            inv,
            now=now,
            raw_token=raw_token,
            app_base_url=self._settings.app_base_url,
        )

    def list_invitations(
        self,
        actor: AuthContext,
        supplier_id: uuid.UUID,
    ) -> ActivationInvitationListResponse:
        """List activation invitations for a supplier (without exposing raw tokens)."""
        supplier = self._get_supplier_for_manage(actor, supplier_id)
        now = datetime.now(UTC)
        rows = list(
            self._session.scalars(
                select(SupplierActivationInvitation)
                .where(SupplierActivationInvitation.supplier_id == supplier.id)
                .order_by(SupplierActivationInvitation.created_at.desc())
            ).all()
        )
        return ActivationInvitationListResponse(
            supplier_id=supplier.id,
            items=[self._to_response(row, now=now) for row in rows],
            total=len(rows),
        )

    def revoke_invitation(
        self,
        actor: AuthContext,
        supplier_id: uuid.UUID,
        invitation_id: uuid.UUID,
        payload: RevokeActivationInvitationRequest,
    ) -> ActivationInvitationResponse:
        """Revoke an unused activation invitation immediately."""
        supplier = self._get_supplier_for_manage(actor, supplier_id)
        inv = self._session.get(SupplierActivationInvitation, invitation_id)
        if inv is None or inv.supplier_id != supplier.id:
            raise NotFoundError(
                "Undangan aktivasi tidak ditemukan.", error_code="ACTIVATION_NOT_FOUND"
            )
        if inv.status == "used":
            raise ConflictError(
                "Undangan yang sudah digunakan tidak dapat dicabut.",
                error_code="ACTIVATION_ALREADY_USED",
            )
        now = datetime.now(UTC)
        if inv.status != "revoked":
            inv.status = "revoked"
            inv.revoked_at = now
            inv.revoked_by = actor.user_id
            inv.revoke_reason = payload.reason.strip()
            self._audit.record_event(
                store_id=supplier.store_id,
                actor_id=actor.user_id,
                action="supplier.activation_invitation_revoked",
                entity_type="supplier",
                entity_id=supplier.id,
                metadata={"invitation_id": str(inv.id), "reason": inv.revoke_reason},
            )
            self._session.commit()
            self._audit.emit_committed_events()
            self._session.refresh(inv)
        return self._to_response(inv, now=now)

    def load_valid_invitation_by_token(
        self,
        raw_payload_or_token: str,
    ) -> tuple[SupplierActivationInvitation, Supplier, Store]:
        """Validate a Supplier Activation QR/token strictly (single-use, unrevoked, unexpired)."""
        try:
            parsed = parse_activation_qr_payload(raw_payload_or_token)
        except InvalidQRPayloadError as exc:
            raise ForbiddenError(str(exc), error_code="INVALID_ACTIVATION_QR") from exc

        token_hash = hash_refresh_token(parsed.code_id)
        inv = self._session.scalars(
            select(SupplierActivationInvitation).where(
                SupplierActivationInvitation.token_hash == token_hash
            )
        ).first()
        if inv is None:
            raise NotFoundError(
                "Tautan atau QR aktivasi supplier tidak terdaftar.",
                error_code="ACTIVATION_TOKEN_NOT_FOUND",
            )

        now = datetime.now(UTC)
        if inv.status == "revoked" or inv.revoked_at is not None:
            raise ForbiddenError(
                "QR atau tautan aktivasi ini telah dicabut oleh Pemilik Toko.",
                error_code="ACTIVATION_TOKEN_REVOKED",
            )
        if inv.status == "used" or inv.used_at is not None:
            raise ConflictError(
                "QR atau tautan aktivasi ini sudah pernah digunakan. Silakan login dengan Google.",
                error_code="ACTIVATION_TOKEN_USED",
            )
        if inv.status == "expired" or ensure_utc(inv.expires_at) <= now:
            raise ForbiddenError(
                "QR atau tautan aktivasi ini sudah kedaluwarsa. "
                "Minta undangan baru ke Pemilik Toko.",
                error_code="ACTIVATION_TOKEN_EXPIRED",
            )

        supplier = self._session.get(Supplier, inv.supplier_id)
        if supplier is None:
            raise NotFoundError("Profil supplier tidak ditemukan.", error_code="SUPPLIER_NOT_FOUND")
        if supplier.cooperation_status != "active":
            raise SupplierInactiveError("Status kemitraan supplier sedang tidak aktif.")
        if supplier.user_id is not None:
            raise ConflictError(
                "Profil mitra pemasok ini sudah terhubung ke akun aktif.",
                error_code="SUPPLIER_ALREADY_LINKED",
            )

        store = self._session.get(Store, supplier.store_id)
        if store is None or store.status != "active":
            raise SupplierInactiveError("Toko UMKM mitra sedang tidak aktif.")

        return inv, supplier, store

    def public_resolve_invitation(
        self,
        raw_payload_or_token: str,
    ) -> PublicActivationResolveResponse:
        """Resolve non-sensitive metadata for an activation QR/token prior to Google OAuth."""
        inv, supplier, store = self.load_valid_invitation_by_token(raw_payload_or_token)
        requires_email = bool(inv.invited_email or supplier.email)
        return PublicActivationResolveResponse(
            valid=True,
            status="pending",
            store_name=store.name,
            supplier_name=supplier.name,
            supplier_code=supplier.supplier_code,
            requires_email_match=requires_email,
            requires_owner_approval=not requires_email,
            expires_at=ensure_utc(inv.expires_at),
            message=(f"Undangan aktivasi valid untuk mitra {supplier.name} di toko {store.name}."),
        )

    def verify_supplier_whatsapp(
        self,
        actor: AuthContext,
        supplier_id: uuid.UUID,
        payload: VerifySupplierWhatsAppRequest,
    ) -> VerifySupplierWhatsAppResponse:
        """Assign and verify an official WhatsApp E.164 sender phone for a supplier."""
        supplier = self._get_supplier_for_manage(actor, supplier_id)
        e164 = normalize_whatsapp_e164(payload.whatsapp_phone)
        if not e164:
            raise InvalidSupplierDataError("Nomor WhatsApp wajib diisi.")

        existing = self._session.scalars(
            select(Supplier).where(
                Supplier.store_id == supplier.store_id,
                Supplier.whatsapp_phone_e164 == e164,
                Supplier.id != supplier.id,
            )
        ).first()
        if existing is not None:
            raise ConflictError(
                f"Nomor WhatsApp {e164} sudah terdaftar untuk mitra lain ({existing.name}).",
                error_code="DUPLICATE_SUPPLIER_WHATSAPP",
            )

        now = datetime.now(UTC)
        supplier.whatsapp_phone_e164 = e164
        supplier.whatsapp_phone_verified = bool(payload.mark_verified)
        supplier.whatsapp_verified_at = now if payload.mark_verified else None
        supplier.whatsapp_verified_by = actor.user_id if payload.mark_verified else None
        supplier.updated_by = actor.user_id

        self._audit.record_event(
            store_id=supplier.store_id,
            actor_id=actor.user_id,
            action="supplier.whatsapp_verified"
            if payload.mark_verified
            else "supplier.whatsapp_unverified",
            entity_type="supplier",
            entity_id=supplier.id,
            metadata={"whatsapp_phone_e164": e164, "verified": bool(payload.mark_verified)},
        )
        try:
            self._session.commit()
        except IntegrityError as exc:
            self._session.rollback()
            self._audit.discard_pending_events()
            raise ConflictError(
                "Nomor WhatsApp sudah digunakan mitra lain di toko ini.",
                error_code="DUPLICATE_SUPPLIER_WHATSAPP",
            ) from exc
        self._audit.emit_committed_events()
        self._session.refresh(supplier)

        return VerifySupplierWhatsAppResponse(
            supplier_id=supplier.id,
            store_id=supplier.store_id,
            whatsapp_phone_e164=supplier.whatsapp_phone_e164,
            whatsapp_phone_verified=supplier.whatsapp_phone_verified,
            whatsapp_verified_at=ensure_utc(supplier.whatsapp_verified_at)
            if supplier.whatsapp_verified_at
            else None,
        )
