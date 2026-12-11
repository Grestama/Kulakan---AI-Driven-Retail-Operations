"""Versioned Recipe & RecipeIngredient ORM models connecting menus to inventory ingredients."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    Uuid,
    func,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin, UUIDPrimaryKeyMixin

if TYPE_CHECKING:
    from app.db.models.product import Product
    from app.db.models.store import Store
    from app.db.models.user import User


class Recipe(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Versioned Bill-of-Materials (BOM) header for a sellable menu item."""

    __tablename__ = "recipes"
    __table_args__ = (
        CheckConstraint("recipe_version >= 1", name="positive_recipe_version"),
        CheckConstraint("output_quantity > 0", name="positive_output_quantity"),
        CheckConstraint(
            "status IN ('draft', 'active', 'superseded', 'archived')",
            name="valid_recipe_status",
        ),
        CheckConstraint(
            "effective_until IS NULL OR effective_until >= effective_from",
            name="valid_effective_window",
        ),
        UniqueConstraint(
            "store_id",
            "menu_product_id",
            "recipe_version",
            name="uq_recipes_store_menu_version",
        ),
        Index(
            "uq_recipes_one_active_per_menu",
            "store_id",
            "menu_product_id",
            unique=True,
            postgresql_where=text("status = 'active'"),
            sqlite_where=text("status = 'active'"),
        ),
        Index(
            "ix_recipes_store_menu_effective",
            "store_id",
            "menu_product_id",
            "effective_from",
        ),
    )

    store_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("stores.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    menu_product_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("products.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    recipe_version: Mapped[int] = mapped_column(Integer, nullable=False)
    output_quantity: Mapped[Decimal] = mapped_column(
        Numeric(12, 3),
        nullable=False,
        default=Decimal("1.000"),
        server_default=text("1.000"),
    )
    output_unit: Mapped[str] = mapped_column(
        String(50),
        nullable=False,
        default="porsi",
        server_default="porsi",
    )
    effective_from: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    effective_until: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        default=None,
    )
    status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="draft",
        server_default="draft",
        index=True,
    )
    change_note: Mapped[str | None] = mapped_column(String(500), nullable=True, default=None)
    is_complete: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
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
    activated_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("users.id", ondelete="SET NULL"),
        nullable=True,
        default=None,
    )
    activated_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        default=None,
    )

    store: Mapped["Store"] = relationship()
    menu_product: Mapped["Product"] = relationship(foreign_keys=[menu_product_id])
    activated_by_user: Mapped["User | None"] = relationship(foreign_keys=[activated_by])
    ingredients: Mapped[list["RecipeIngredient"]] = relationship(
        back_populates="recipe",
        cascade="all, delete-orphan",
        order_by="RecipeIngredient.line_number.asc()",
    )


class RecipeIngredient(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    """Single ingredient composition line inside a versioned Recipe."""

    __tablename__ = "recipe_ingredients"
    __table_args__ = (
        CheckConstraint("line_number >= 1", name="positive_line_number"),
        CheckConstraint("quantity > 0", name="positive_quantity"),
        CheckConstraint("pack_size IS NULL OR pack_size > 0", name="positive_pack_size"),
        UniqueConstraint(
            "recipe_id",
            "ingredient_product_id",
            name="uq_recipe_ingredients_recipe_ingredient",
        ),
        UniqueConstraint(
            "recipe_id",
            "line_number",
            name="uq_recipe_ingredients_recipe_line",
        ),
    )

    store_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("stores.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    recipe_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("recipes.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    ingredient_product_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("products.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    line_number: Mapped[int] = mapped_column(Integer, nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(14, 3), nullable=False)
    unit: Mapped[str] = mapped_column(String(50), nullable=False)
    pack_size: Mapped[Decimal | None] = mapped_column(
        Numeric(14, 3),
        nullable=True,
        default=None,
    )
    preparation_notes: Mapped[str | None] = mapped_column(String(500), nullable=True, default=None)

    recipe: Mapped["Recipe"] = relationship(back_populates="ingredients")
    ingredient_product: Mapped["Product"] = relationship(foreign_keys=[ingredient_product_id])
