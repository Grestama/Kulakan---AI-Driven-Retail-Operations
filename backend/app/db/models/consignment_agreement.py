"""ConsignmentAgreement ORM model storing negotiated supplier consignment terms."""

import uuid
from datetime import date, datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    JSON,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.db.models.consignment_receipt import ConsignmentReceipt
    from app.db.models.supplier import Supplier


class ConsignmentAgreement(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Store-supplier consignment agreement with extensible structured JSONB terms."""

    __tablename__ = "consignment_agreements"
    __table_args__ = (
        CheckConstraint(
            (
                "status IN ('draft', 'pending_approval', 'active', 'suspended', "
                "'expired', 'terminated')"
            ),
            name="valid_agreement_status",
        ),
        CheckConstraint(
            "effective_until IS NULL OR effective_until >= effective_from",
            name="valid_effective_dates",
        ),
        UniqueConstraint(
            "store_id",
            "agreement_number",
            name="uq_consignment_agreements_store_id_agreement_number",
        ),
        Index(
            "ix_consignment_agreements_store_supplier_status",
            "store_id",
            "supplier_id",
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
        ForeignKey("suppliers.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    agreement_number: Mapped[str] = mapped_column(String(64), nullable=False)
    terms_summary: Mapped[str] = mapped_column(String(1000), nullable=False)
    terms_data: Mapped[dict[str, Any]] = mapped_column(
        JSON().with_variant(JSONB(), "postgresql"),
        nullable=False,
    )
    effective_from: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    effective_until: Mapped[date | None] = mapped_column(Date, nullable=True, index=True)
    status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="draft",
        server_default="draft",
        index=True,
    )
    version: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
        server_default="1",
    )
    approved_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
    )
    approved_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        default=None,
    )
    terminated_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
    )
    terminated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        default=None,
    )
    termination_reason: Mapped[str | None] = mapped_column(
        String(500),
        nullable=True,
        default=None,
    )
    created_by: Mapped[uuid.UUID | None] = mapped_column(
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

    supplier: Mapped["Supplier"] = relationship(back_populates="agreements")
    receipts: Mapped[list["ConsignmentReceipt"]] = relationship(back_populates="agreement")
