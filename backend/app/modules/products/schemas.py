"""Pydantic request and response schemas for Product Catalog and Product Alias APIs."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.modules.products.validators import (
    MAX_ALIAS_LENGTH,
    MAX_CATEGORY_LENGTH,
    MAX_PRODUCT_NAME_LENGTH,
    MAX_UNIT_LENGTH,
    ProductCatalogType,
    ProductStatus,
)


def _reject_float_price(value: Any) -> Any:
    if isinstance(value, bool):
        raise ValueError("Sale price must be a numeric amount, not a boolean.")
    if isinstance(value, float):
        # Convert cleanly via str to preserve decimal representation from JSON numbers,
        # while downstream Decimal validation enforces precision and range.
        return str(value)
    return value


def _reject_bool_shelf_life(value: Any) -> Any:
    if isinstance(value, bool):
        raise ValueError("Shelf life days must be an integer, not a boolean.")
    if isinstance(value, float):
        raise ValueError("Shelf life days must be a whole integer.")
    return value


class ProductAliasResponse(BaseModel):
    """Public representation of a product alias."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    product_id: uuid.UUID
    alias: str
    normalized_alias: str
    is_active: bool
    created_at: datetime
    updated_at: datetime
    created_by: uuid.UUID | None


class ProductAliasListResponse(BaseModel):
    """List of aliases associated with a single product."""

    product_id: uuid.UUID
    items: list[ProductAliasResponse]
    total: int


class ProductAliasMutationResponse(BaseModel):
    """Alias creation/update response including ambiguity visibility across store catalog."""

    alias: ProductAliasResponse
    ambiguous_product_ids: list[uuid.UUID] = Field(default_factory=list)
    has_ambiguous_matches: bool = False


class CreateProductAliasRequest(BaseModel):
    """Payload to create a new alias for a product."""

    model_config = ConfigDict(extra="forbid")

    alias: str = Field(min_length=1, max_length=MAX_ALIAS_LENGTH)


class UpdateProductAliasRequest(BaseModel):
    """Payload to update an existing product alias."""

    model_config = ConfigDict(extra="forbid")

    alias: str = Field(min_length=1, max_length=MAX_ALIAS_LENGTH)


class CreateProductRequest(BaseModel):
    """Payload to register a new product in the authenticated user's store catalog."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=MAX_PRODUCT_NAME_LENGTH)
    category: str = Field(min_length=1, max_length=MAX_CATEGORY_LENGTH)
    unit: str = Field(min_length=1, max_length=MAX_UNIT_LENGTH)
    catalog_type: ProductCatalogType = ProductCatalogType.STANDARD
    sale_price: Decimal = Field(ge=Decimal("0"))
    shelf_life_days: int | None = Field(default=None, ge=1, le=3650)
    min_stock_threshold: int | None = Field(default=None, ge=0, le=1_000_000)
    target_stock_level: int | None = Field(default=None, ge=0, le=1_000_000)
    preferred_supplier_id: uuid.UUID | None = None
    reorder_lead_time_days: int | None = Field(default=None, ge=0, le=365)
    default_purchase_unit: str | None = Field(default=None, max_length=MAX_UNIT_LENGTH)
    default_purchase_pack_size: Decimal | None = Field(default=None, gt=Decimal("0"))
    reorder_notes: str | None = Field(default=None, max_length=500)
    aliases: list[str] = Field(default_factory=list, max_length=50)
    store_id: uuid.UUID | None = None

    @field_validator("default_purchase_unit", "reorder_notes")
    @classmethod
    def _strip_create_reorder_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None

    @field_validator("sale_price", mode="before")
    @classmethod
    def _coerce_price_safely(cls, value: Any) -> Any:
        return _reject_float_price(value)

    @field_validator(
        "shelf_life_days",
        "min_stock_threshold",
        "target_stock_level",
        "reorder_lead_time_days",
        mode="before",
    )
    @classmethod
    def _validate_shelf_life_not_bool(cls, value: Any) -> Any:
        if value is None:
            return None
        return _reject_bool_shelf_life(value)


class UpdateProductRequest(BaseModel):
    """Payload to update permitted product catalog fields."""

    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=MAX_PRODUCT_NAME_LENGTH)
    category: str | None = Field(default=None, min_length=1, max_length=MAX_CATEGORY_LENGTH)
    unit: str | None = Field(default=None, min_length=1, max_length=MAX_UNIT_LENGTH)
    catalog_type: ProductCatalogType | None = None
    sale_price: Decimal | None = Field(default=None, ge=Decimal("0"))
    shelf_life_days: int | None = Field(default=None, ge=1, le=3650)
    min_stock_threshold: int | None = Field(default=None, ge=0, le=1_000_000)
    target_stock_level: int | None = Field(default=None, ge=0, le=1_000_000)
    preferred_supplier_id: uuid.UUID | None = None
    reorder_lead_time_days: int | None = Field(default=None, ge=0, le=365)
    default_purchase_unit: str | None = Field(default=None, max_length=MAX_UNIT_LENGTH)
    default_purchase_pack_size: Decimal | None = Field(default=None, gt=Decimal("0"))
    reorder_notes: str | None = Field(default=None, max_length=500)

    @field_validator("default_purchase_unit", "reorder_notes")
    @classmethod
    def _strip_update_reorder_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        return stripped or None

    @field_validator("sale_price", mode="before")
    @classmethod
    def _coerce_optional_price_safely(cls, value: Any) -> Any:
        if value is None:
            return None
        return _reject_float_price(value)

    @field_validator(
        "shelf_life_days",
        "min_stock_threshold",
        "target_stock_level",
        "reorder_lead_time_days",
        mode="before",
    )
    @classmethod
    def _validate_optional_shelf_life_not_bool(cls, value: Any) -> Any:
        if value is None:
            return None
        return _reject_bool_shelf_life(value)


class ProductResponse(BaseModel):
    """Public representation of a store product catalog record."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    store_id: uuid.UUID
    name: str
    normalized_name: str
    category: str
    unit: str
    sale_price: Decimal
    status: ProductStatus
    catalog_type: ProductCatalogType = ProductCatalogType.STANDARD
    shelf_life_days: int | None
    min_stock_threshold: int | None = None
    target_stock_level: int | None = None
    preferred_supplier_id: uuid.UUID | None = None
    reorder_lead_time_days: int | None = None
    default_purchase_unit: str | None = None
    default_purchase_pack_size: Decimal | None = None
    reorder_notes: str | None = None
    aliases: list[ProductAliasResponse]
    created_at: datetime
    updated_at: datetime
    created_by: uuid.UUID | None
    updated_by: uuid.UUID | None


class ProductListResponse(BaseModel):
    """Paginated product catalog response."""

    items: list[ProductResponse]
    total: int
    offset: int
    limit: int


class ProductCandidateLookupResponse(BaseModel):
    """Deterministic alias/name lookup response preserving ambiguous matches."""

    query: str
    normalized_query: str
    match_status: Literal["no_match", "exact", "ambiguous"]
    is_ambiguous: bool
    candidate_count: int
    candidates: list[ProductResponse]
