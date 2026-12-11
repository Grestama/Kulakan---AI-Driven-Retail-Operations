"""Supplier and SupplierQRIdentity ORM models for store-scoped supplier management."""

import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    String,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.db.models.consignment_agreement import ConsignmentAgreement
    from app.db.models.consignment_receipt import ConsignmentReceipt
    from app.db.models.store import Store
    from app.db.models.supplier_product import SupplierProduct


class Supplier(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Store-scoped supplier profile with optional 1-to-1 supplier user account link."""

    __tablename__ = "suppliers"
    __table_args__ = (
        CheckConstraint(
            "cooperation_status IN ('active', 'suspended', 'inactive')",
            name="valid_cooperation_status",
        ),
        UniqueConstraint(
            "store_id",
            "supplier_code",
            name="uq_suppliers_store_id_supplier_code",
        ),
        Index("ix_suppliers_store_id_status", "store_id", "cooperation_status"),
        Index(
            "uq_suppliers_store_user_id",
            "store_id",
            "user_id",
            unique=True,
            postgresql_where=text("user_id IS NOT NULL"),
            sqlite_where=text("user_id IS NOT NULL"),
        ),
        Index(
            "uq_suppliers_store_whatsapp_e164",
            "store_id",
            "whatsapp_phone_e164",
            unique=True,
            postgresql_where=text("whatsapp_phone_e164 IS NOT NULL"),
            sqlite_where=text("whatsapp_phone_e164 IS NOT NULL"),
        ),
    )

    store_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("stores.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    supplier_code: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    normalized_name: Mapped[str] = mapped_column(String(200), nullable=False, index=True)
    contact_person: Mapped[str | None] = mapped_column(String(200), nullable=True, default=None)
    phone: Mapped[str | None] = mapped_column(String(32), nullable=True, default=None)
    email: Mapped[str | None] = mapped_column(String(320), nullable=True, default=None)
    address: Mapped[str | None] = mapped_column(String(500), nullable=True, default=None)
    business_location: Mapped[str | None] = mapped_column(String(255), nullable=True, default=None)
    cooperation_status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="active",
        server_default="active",
        index=True,
    )
    qr_code_id: Mapped[str | None] = mapped_column(
        String(128),
        nullable=True,
        unique=True,
        index=True,
    )
    qr_is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=text("true"),
        index=True,
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
    )
    whatsapp_phone_e164: Mapped[str | None] = mapped_column(
        String(32),
        nullable=True,
        default=None,
        index=True,
    )
    whatsapp_phone_verified: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
        index=True,
    )
    whatsapp_verified_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        default=None,
    )
    whatsapp_verified_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
    )
    updated_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
    )

    store: Mapped["Store"] = relationship(back_populates="suppliers")
    qr_identities: Mapped[list["SupplierQRIdentity"]] = relationship(
        back_populates="supplier",
        order_by="SupplierQRIdentity.issued_at.desc()",
    )
    supplier_products: Mapped[list["SupplierProduct"]] = relationship(
        back_populates="supplier",
    )
    agreements: Mapped[list["ConsignmentAgreement"]] = relationship(
        back_populates="supplier",
    )
    receipts: Mapped[list["ConsignmentReceipt"]] = relationship(
        back_populates="supplier",
    )
    activation_invitations: Mapped[list["SupplierActivationInvitation"]] = relationship(
        back_populates="supplier",
        order_by="SupplierActivationInvitation.created_at.desc()",
    )


class SupplierQRIdentity(UUIDPrimaryKeyMixin, Base):
    """Historical & active supplier QR identity ledger preventing revoked ID reuse."""

    __tablename__ = "supplier_qr_identities"
    __table_args__ = (
        Index("ix_supplier_qr_identities_supplier_active", "supplier_id", "is_active"),
        Index(
            "uq_supplier_qr_identities_one_active_per_supplier",
            "supplier_id",
            unique=True,
            postgresql_where=text("is_active"),
            sqlite_where=text("is_active"),
        ),
    )

    store_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("stores.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    supplier_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("suppliers.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    qr_code_id: Mapped[str] = mapped_column(
        String(128),
        nullable=False,
        unique=True,
        index=True,
    )
    payload_version: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        default="V1",
        server_default="V1",
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=text("true"),
        index=True,
    )
    issued_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    revoked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        default=None,
    )
    revoked_reason: Mapped[str | None] = mapped_column(
        String(64),
        nullable=True,
        default=None,
    )
    issued_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
    )
    revoked_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
    )

    supplier: Mapped["Supplier"] = relationship(back_populates="qr_identities")


class SupplierActivationInvitation(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Single-use, expiring, revocable Supplier Activation QR invitation ledger."""

    __tablename__ = "supplier_activation_invitations"
    __table_args__ = (
        CheckConstraint(
            "status IN ('pending', 'used', 'revoked', 'expired')",
            name="valid_supplier_activation_status",
        ),
        Index(
            "ix_supplier_activation_invitations_supplier_status",
            "supplier_id",
            "status",
        ),
        Index(
            "ix_supplier_activation_invitations_store_status",
            "store_id",
            "status",
        ),
    )

    store_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("stores.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    supplier_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("suppliers.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    token_hash: Mapped[str] = mapped_column(
        String(128),
        nullable=False,
        unique=True,
        index=True,
    )
    token_preview: Mapped[str] = mapped_column(String(24), nullable=False)
    invited_email: Mapped[str | None] = mapped_column(
        String(320),
        nullable=True,
        default=None,
        index=True,
    )
    invited_whatsapp_e164: Mapped[str | None] = mapped_column(
        String(32),
        nullable=True,
        default=None,
    )
    status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="pending",
        server_default="pending",
        index=True,
    )
    expires_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )
    used_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        default=None,
    )
    used_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
    )
    revoked_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        default=None,
    )
    revoked_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
    )
    revoke_reason: Mapped[str | None] = mapped_column(
        String(120),
        nullable=True,
        default=None,
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
    )
    notes: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
        default=None,
    )

    supplier: Mapped["Supplier"] = relationship(back_populates="activation_invitations")
