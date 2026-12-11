"""Product Catalog & Alias Management business logic enforcing RBAC, tenant scope & audits."""

import uuid
from decimal import Decimal
from typing import Any, Literal

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.security.dependencies import (
    AuthContext,
    assert_same_store,
    assert_store_parameter_matches_scope,
)
from app.core.security.permissions import Permission, UserRole
from app.db.models.product import Product
from app.db.models.product_alias import ProductAlias
from app.modules.audit.service import AuditService
from app.modules.products.exceptions import (
    DuplicateProductAliasError,
    DuplicateProductError,
    InvalidProductDataError,
    ProductAliasNotFoundError,
    ProductNotFoundError,
)
from app.modules.products.repository import ProductRepository
from app.modules.products.schemas import (
    CreateProductAliasRequest,
    CreateProductRequest,
    ProductAliasListResponse,
    ProductAliasMutationResponse,
    ProductAliasResponse,
    ProductCandidateLookupResponse,
    ProductListResponse,
    ProductResponse,
    UpdateProductAliasRequest,
    UpdateProductRequest,
)
from app.modules.products.validators import (
    MAX_ALIAS_LENGTH,
    MAX_CATEGORY_LENGTH,
    MAX_PRODUCT_NAME_LENGTH,
    MAX_UNIT_LENGTH,
    ProductCatalogType,
    ProductSortField,
    ProductStatus,
    clean_display_text,
    normalize_catalog_text,
    validate_sale_price,
    validate_shelf_life_days,
)
from app.shared.exceptions.base import ForbiddenError


class ProductService:
    """Deterministic business service for Product Catalog and Product Alias operations."""

    def __init__(self, session: Session) -> None:
        self._session = session
        self._repo = ProductRepository(session)
        self._audit = AuditService(session)

    @staticmethod
    def _to_alias_response(alias: ProductAlias) -> ProductAliasResponse:
        return ProductAliasResponse(
            id=alias.id,
            product_id=alias.product_id,
            alias=alias.alias,
            normalized_alias=alias.normalized_alias,
            is_active=alias.is_active,
            created_at=alias.created_at,
            updated_at=alias.updated_at,
            created_by=alias.created_by,
        )

    @classmethod
    def _to_product_response(
        cls,
        product: Product,
        *,
        active_aliases_only: bool = False,
    ) -> ProductResponse:
        aliases = [
            cls._to_alias_response(a)
            for a in product.aliases
            if (not active_aliases_only or a.is_active)
        ]
        return ProductResponse(
            id=product.id,
            store_id=product.store_id,
            name=product.name,
            normalized_name=product.normalized_name,
            category=product.category,
            unit=product.unit,
            sale_price=Decimal(product.sale_price).quantize(Decimal("0.01")),
            status=ProductStatus(product.status),
            catalog_type=ProductCatalogType(
                getattr(product, "catalog_type", None) or ProductCatalogType.STANDARD.value
            ),
            shelf_life_days=product.shelf_life_days,
            min_stock_threshold=product.min_stock_threshold,
            target_stock_level=getattr(product, "target_stock_level", None),
            preferred_supplier_id=getattr(product, "preferred_supplier_id", None),
            reorder_lead_time_days=getattr(product, "reorder_lead_time_days", None),
            default_purchase_unit=getattr(product, "default_purchase_unit", None),
            default_purchase_pack_size=getattr(product, "default_purchase_pack_size", None),
            reorder_notes=getattr(product, "reorder_notes", None),
            aliases=aliases,
            created_at=product.created_at,
            updated_at=product.updated_at,
            created_by=product.created_by,
            updated_by=product.updated_by,
        )

    def _flush_or_conflict(self, conflict_error: Exception) -> None:
        """Flush pending ORM statements, converting unique constraint races to 409."""
        try:
            self._session.flush()
        except IntegrityError as exc:
            self._session.rollback()
            self._audit.discard_pending_events()
            raise conflict_error from exc

    def _commit_with_audit(self, *, conflict_error: Exception | None = None) -> None:
        """Commit transaction safely; roll back and discard pending audit logs on failure."""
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

    def _get_authorized_product(self, actor: AuthContext, product_id: uuid.UUID) -> Product:
        product = self._repo.get_by_id_with_aliases(product_id)
        if product is None:
            raise ProductNotFoundError("Product was not found.")
        assert_same_store(actor, product.store_id)
        return product

    def create_product(
        self,
        actor: AuthContext,
        payload: CreateProductRequest,
    ) -> ProductResponse:
        """Create a new product (and optional initial aliases) in the actor's store."""
        store_id = assert_store_parameter_matches_scope(actor, payload.store_id)
        cleaned_name = clean_display_text(
            payload.name,
            field_name="Product name",
            max_length=MAX_PRODUCT_NAME_LENGTH,
        )
        normalized_name = normalize_catalog_text(cleaned_name)
        cleaned_category = clean_display_text(
            payload.category,
            field_name="Category",
            max_length=MAX_CATEGORY_LENGTH,
        )
        cleaned_unit = clean_display_text(
            payload.unit,
            field_name="Unit",
            max_length=MAX_UNIT_LENGTH,
        )
        sale_price = validate_sale_price(payload.sale_price)
        shelf_life_days = validate_shelf_life_days(payload.shelf_life_days)

        if self._repo.get_by_normalized_name(store_id, normalized_name) is not None:
            raise DuplicateProductError(
                f"A product named '{cleaned_name}' already exists in this store."
            )

        prepared_aliases: list[tuple[str, str]] = []
        seen_norm_aliases: set[str] = set()
        for raw_alias in payload.aliases:
            cleaned_alias = clean_display_text(
                raw_alias,
                field_name="Alias",
                max_length=MAX_ALIAS_LENGTH,
            )
            norm_alias = normalize_catalog_text(cleaned_alias)
            if norm_alias in seen_norm_aliases:
                raise DuplicateProductAliasError(
                    f"Duplicate alias '{cleaned_alias}' in product registration request."
                )
            seen_norm_aliases.add(norm_alias)
            prepared_aliases.append((cleaned_alias, norm_alias))

        if (
            payload.target_stock_level is not None
            and payload.min_stock_threshold is not None
            and payload.target_stock_level < payload.min_stock_threshold
        ):
            raise InvalidProductDataError("Target stok tidak boleh lebih kecil dari minimum stok.")

        product = Product(
            store_id=store_id,
            name=cleaned_name,
            normalized_name=normalized_name,
            category=cleaned_category,
            unit=cleaned_unit,
            sale_price=sale_price,
            status=ProductStatus.ACTIVE.value,
            catalog_type=payload.catalog_type.value,
            shelf_life_days=shelf_life_days,
            min_stock_threshold=payload.min_stock_threshold,
            target_stock_level=payload.target_stock_level,
            preferred_supplier_id=payload.preferred_supplier_id,
            reorder_lead_time_days=payload.reorder_lead_time_days,
            default_purchase_unit=(
                payload.default_purchase_unit.strip().lower()[:50]
                if payload.default_purchase_unit
                else None
            ),
            default_purchase_pack_size=payload.default_purchase_pack_size,
            reorder_notes=payload.reorder_notes,
            created_by=actor.user_id,
            updated_by=actor.user_id,
        )
        self._session.add(product)
        self._flush_or_conflict(
            DuplicateProductError(f"A product named '{cleaned_name}' already exists in this store.")
        )

        alias_records: list[ProductAlias] = []
        for cleaned_alias, norm_alias in prepared_aliases:
            alias_record = ProductAlias(
                product_id=product.id,
                alias=cleaned_alias,
                normalized_alias=norm_alias,
                is_active=True,
                created_by=actor.user_id,
            )
            self._session.add(alias_record)
            alias_records.append(alias_record)
        if alias_records:
            self._flush_or_conflict(
                DuplicateProductAliasError(
                    "Duplicate alias detected in product registration request."
                )
            )

        self._audit.record_event(
            store_id=store_id,
            actor_id=actor.user_id,
            action="product.created",
            entity_type="product",
            entity_id=product.id,
            metadata={
                "name": product.name,
                "category": product.category,
                "unit": product.unit,
                "sale_price": str(sale_price),
                "shelf_life_days": product.shelf_life_days,
                "status": product.status,
            },
        )
        for alias_record in alias_records:
            other_matches = self._repo.find_products_matching_term(
                store_id,
                alias_record.normalized_alias,
                active_only=True,
                exclude_product_id=product.id,
            )
            self._audit.record_event(
                store_id=store_id,
                actor_id=actor.user_id,
                action="product_alias.created",
                entity_type="product_alias",
                entity_id=alias_record.id,
                metadata={
                    "product_id": str(product.id),
                    "alias": alias_record.alias,
                    "normalized_alias": alias_record.normalized_alias,
                    "ambiguous_product_ids": [str(m.id) for m in other_matches],
                },
            )

        self._commit_with_audit(
            conflict_error=DuplicateProductError(
                f"A product named '{cleaned_name}' already exists in this store."
            )
        )
        refreshed = self._repo.get_by_id_with_aliases(product.id)
        assert refreshed is not None
        return self._to_product_response(refreshed)

    def list_products(
        self,
        actor: AuthContext,
        *,
        store_id_filter: uuid.UUID | None = None,
        search: str | None = None,
        category: str | None = None,
        status: ProductStatus | None = None,
        catalog_type: ProductCatalogType | None = None,
        sort_by: ProductSortField = ProductSortField.CREATED_AT,
        sort_order: Literal["asc", "desc"] = "desc",
        offset: int = 0,
        limit: int = 50,
    ) -> ProductListResponse:
        """List store-scoped products enforcing cashier active-only visibility."""
        effective_store_id = assert_store_parameter_matches_scope(actor, store_id_filter)

        is_cashier = actor.role == UserRole.CASHIER
        effective_status = status
        if is_cashier:
            if status == ProductStatus.INACTIVE:
                raise ForbiddenError("Cashiers are not authorized to view inactive products.")
            effective_status = ProductStatus.ACTIVE

        norm_search = normalize_catalog_text(search) if search and search.strip() else None
        norm_category = normalize_catalog_text(category) if category and category.strip() else None

        items, total = self._repo.list_products(
            store_id=effective_store_id,
            normalized_search=norm_search,
            normalized_category=norm_category,
            status=effective_status,
            catalog_type=catalog_type,
            sort_by=sort_by,
            sort_order=sort_order,
            offset=offset,
            limit=limit,
        )
        return ProductListResponse(
            items=[
                self._to_product_response(item, active_aliases_only=is_cashier) for item in items
            ],
            total=total,
            offset=offset,
            limit=limit,
        )

    def get_product(self, actor: AuthContext, product_id: uuid.UUID) -> ProductResponse:
        """Retrieve product details within the actor's store scope."""
        product = self._get_authorized_product(actor, product_id)
        is_cashier = actor.role == UserRole.CASHIER
        if is_cashier and product.status != ProductStatus.ACTIVE.value:
            raise ForbiddenError("Cashiers are not authorized to view inactive products.")
        return self._to_product_response(product, active_aliases_only=is_cashier)

    def update_product(
        self,
        actor: AuthContext,
        product_id: uuid.UUID,
        payload: UpdateProductRequest,
    ) -> ProductResponse:
        """Update permitted product fields and record non-duplicated audit events."""
        product = self._get_authorized_product(actor, product_id)
        fields_set = payload.model_fields_set

        non_price_changes: dict[str, dict[str, Any]] = {}
        price_change: dict[str, str] | None = None

        for required_field, label in (
            ("name", "Product name"),
            ("category", "Category"),
            ("unit", "Unit"),
            ("catalog_type", "Catalog type"),
            ("sale_price", "Sale price"),
        ):
            if required_field in fields_set and getattr(payload, required_field) is None:
                raise InvalidProductDataError(f"{label} cannot be null.")

        if "name" in fields_set and payload.name is not None:
            cleaned_name = clean_display_text(
                payload.name,
                field_name="Product name",
                max_length=MAX_PRODUCT_NAME_LENGTH,
            )
            norm_name = normalize_catalog_text(cleaned_name)
            if norm_name != product.normalized_name:
                existing = self._repo.get_by_normalized_name(product.store_id, norm_name)
                if existing is not None and existing.id != product.id:
                    raise DuplicateProductError(
                        f"A product named '{cleaned_name}' already exists in this store."
                    )
            if cleaned_name != product.name:
                non_price_changes["name"] = {"old": product.name, "new": cleaned_name}
                product.name = cleaned_name
                product.normalized_name = norm_name

        if "category" in fields_set and payload.category is not None:
            cleaned_cat = clean_display_text(
                payload.category,
                field_name="Category",
                max_length=MAX_CATEGORY_LENGTH,
            )
            if cleaned_cat != product.category:
                non_price_changes["category"] = {"old": product.category, "new": cleaned_cat}
                product.category = cleaned_cat

        if "unit" in fields_set and payload.unit is not None:
            cleaned_unit = clean_display_text(
                payload.unit,
                field_name="Unit",
                max_length=MAX_UNIT_LENGTH,
            )
            if cleaned_unit != product.unit:
                non_price_changes["unit"] = {"old": product.unit, "new": cleaned_unit}
                product.unit = cleaned_unit

        if "sale_price" in fields_set and payload.sale_price is not None:
            new_price = validate_sale_price(payload.sale_price)
            old_price = Decimal(product.sale_price).quantize(Decimal("0.01"))
            if new_price != old_price:
                if not actor.has_permission(Permission.PRODUCTS_PRICE_UPDATE):
                    raise ForbiddenError(
                        "Perubahan harga jual produk memerlukan izin Pemilik Toko."
                    )
                price_change = {
                    "previous_sale_price": str(old_price),
                    "new_sale_price": str(new_price),
                }
                product.sale_price = new_price

        if "shelf_life_days" in fields_set:
            new_shelf_life = validate_shelf_life_days(payload.shelf_life_days)
            if new_shelf_life != product.shelf_life_days:
                non_price_changes["shelf_life_days"] = {
                    "old": product.shelf_life_days,
                    "new": new_shelf_life,
                }
                product.shelf_life_days = new_shelf_life

        if "min_stock_threshold" in fields_set:
            new_min_stock = payload.min_stock_threshold
            if new_min_stock != product.min_stock_threshold:
                non_price_changes["min_stock_threshold"] = {
                    "old": product.min_stock_threshold,
                    "new": new_min_stock,
                }
                product.min_stock_threshold = new_min_stock

        if "catalog_type" in fields_set and payload.catalog_type is not None:
            new_ctype = payload.catalog_type.value
            if new_ctype != product.catalog_type:
                non_price_changes["catalog_type"] = {
                    "old": product.catalog_type,
                    "new": new_ctype,
                }
                product.catalog_type = new_ctype

        for extra_col in (
            "target_stock_level",
            "preferred_supplier_id",
            "reorder_lead_time_days",
            "default_purchase_unit",
            "default_purchase_pack_size",
            "reorder_notes",
        ):
            if extra_col in fields_set:
                new_val = getattr(payload, extra_col)
                if extra_col == "default_purchase_unit" and new_val is not None:
                    new_val = new_val.strip().lower()[:50]
                old_val = getattr(product, extra_col)
                if new_val != old_val:
                    non_price_changes[extra_col] = {
                        "old": str(old_val) if old_val is not None else None,
                        "new": str(new_val) if new_val is not None else None,
                    }
                    setattr(product, extra_col, new_val)

        if (
            product.target_stock_level is not None
            and product.min_stock_threshold is not None
            and product.target_stock_level < product.min_stock_threshold
        ):
            raise InvalidProductDataError("Target stok tidak boleh lebih kecil dari minimum stok.")

        if non_price_changes or price_change:
            product.updated_by = actor.user_id
            if price_change:
                self._audit.record_event(
                    store_id=product.store_id,
                    actor_id=actor.user_id,
                    actor_role=actor.role.value,
                    action="product.price_changed",
                    entity_type="product",
                    entity_id=product.id,
                    previous_value={"sale_price": price_change["previous_sale_price"]},
                    new_value={"sale_price": price_change["new_sale_price"]},
                    metadata=price_change,
                )
            if non_price_changes:
                prev_fields = {k: v["old"] for k, v in non_price_changes.items()}
                new_fields = {k: v["new"] for k, v in non_price_changes.items()}
                self._audit.record_event(
                    store_id=product.store_id,
                    actor_id=actor.user_id,
                    actor_role=actor.role.value,
                    action="product.updated",
                    entity_type="product",
                    entity_id=product.id,
                    previous_value=prev_fields,
                    new_value=new_fields,
                    metadata={"changes": non_price_changes},
                )
            self._commit_with_audit(
                conflict_error=DuplicateProductError(
                    "A product with the requested name already exists in this store."
                )
            )
            refreshed = self._repo.get_by_id_with_aliases(product.id)
            assert refreshed is not None
            return self._to_product_response(refreshed)

        return self._to_product_response(product)

    def deactivate_product(
        self,
        actor: AuthContext,
        product_id: uuid.UUID,
    ) -> ProductResponse:
        """Deactivate a product softly while preserving historical records and aliases."""
        product = self._get_authorized_product(actor, product_id)
        if product.status != ProductStatus.INACTIVE.value:
            previous_status = product.status
            product.status = ProductStatus.INACTIVE.value
            product.updated_by = actor.user_id
            self._audit.record_event(
                store_id=product.store_id,
                actor_id=actor.user_id,
                action="product.deactivated",
                entity_type="product",
                entity_id=product.id,
                metadata={
                    "previous_status": previous_status,
                    "new_status": ProductStatus.INACTIVE.value,
                },
            )
            self._commit_with_audit()
            refreshed = self._repo.get_by_id_with_aliases(product.id)
            assert refreshed is not None
            return self._to_product_response(refreshed)

        return self._to_product_response(product)

    def list_aliases(
        self,
        actor: AuthContext,
        product_id: uuid.UUID,
        *,
        include_inactive: bool = False,
    ) -> ProductAliasListResponse:
        """List aliases belonging to a product within the actor's authorized store."""
        product = self._get_authorized_product(actor, product_id)
        is_cashier = actor.role == UserRole.CASHIER
        if is_cashier and product.status != ProductStatus.ACTIVE.value:
            raise ForbiddenError(
                "Cashiers are not authorized to view aliases of inactive products."
            )

        active_only = is_cashier or not include_inactive
        aliases = self._repo.list_aliases(product.id, active_only=active_only)
        return ProductAliasListResponse(
            product_id=product.id,
            items=[self._to_alias_response(a) for a in aliases],
            total=len(aliases),
        )

    def create_alias(
        self,
        actor: AuthContext,
        product_id: uuid.UUID,
        payload: CreateProductAliasRequest,
    ) -> ProductAliasMutationResponse:
        """Add an alias to an authorized store product and report any store ambiguity."""
        product = self._get_authorized_product(actor, product_id)
        cleaned_alias = clean_display_text(
            payload.alias,
            field_name="Alias",
            max_length=MAX_ALIAS_LENGTH,
        )
        normalized_alias = normalize_catalog_text(cleaned_alias)

        if self._repo.get_alias_by_normalized(product.id, normalized_alias) is not None:
            raise DuplicateProductAliasError(
                f"Alias '{cleaned_alias}' already exists on this product."
            )

        alias_record = ProductAlias(
            product_id=product.id,
            alias=cleaned_alias,
            normalized_alias=normalized_alias,
            is_active=True,
            created_by=actor.user_id,
        )
        self._session.add(alias_record)
        self._flush_or_conflict(
            DuplicateProductAliasError(f"Alias '{cleaned_alias}' already exists on this product.")
        )

        other_matches = self._repo.find_products_matching_term(
            product.store_id,
            normalized_alias,
            active_only=True,
            exclude_product_id=product.id,
        )
        ambiguous_ids = [match.id for match in other_matches]

        self._audit.record_event(
            store_id=product.store_id,
            actor_id=actor.user_id,
            action="product_alias.created",
            entity_type="product_alias",
            entity_id=alias_record.id,
            metadata={
                "product_id": str(product.id),
                "alias": alias_record.alias,
                "normalized_alias": alias_record.normalized_alias,
                "ambiguous_product_ids": [str(pid) for pid in ambiguous_ids],
            },
        )
        self._commit_with_audit(
            conflict_error=DuplicateProductAliasError(
                f"Alias '{cleaned_alias}' already exists on this product."
            )
        )
        self._session.refresh(alias_record)

        return ProductAliasMutationResponse(
            alias=self._to_alias_response(alias_record),
            ambiguous_product_ids=ambiguous_ids,
            has_ambiguous_matches=bool(ambiguous_ids),
        )

    def update_alias(
        self,
        actor: AuthContext,
        product_id: uuid.UUID,
        alias_id: uuid.UUID,
        payload: UpdateProductAliasRequest,
    ) -> ProductAliasMutationResponse:
        """Update an existing alias belonging to the specified product."""
        product = self._get_authorized_product(actor, product_id)
        alias_record = self._repo.get_alias_by_id(alias_id, product.id)
        if alias_record is None:
            raise ProductAliasNotFoundError("Product alias was not found.")

        cleaned_alias = clean_display_text(
            payload.alias,
            field_name="Alias",
            max_length=MAX_ALIAS_LENGTH,
        )
        normalized_alias = normalize_catalog_text(cleaned_alias)

        if normalized_alias != alias_record.normalized_alias:
            existing = self._repo.get_alias_by_normalized(product.id, normalized_alias)
            if existing is not None and existing.id != alias_record.id:
                raise DuplicateProductAliasError(
                    f"Alias '{cleaned_alias}' already exists on this product."
                )

        if cleaned_alias != alias_record.alias:
            previous_alias = alias_record.alias
            alias_record.alias = cleaned_alias
            alias_record.normalized_alias = normalized_alias
            self._audit.record_event(
                store_id=product.store_id,
                actor_id=actor.user_id,
                action="product_alias.updated",
                entity_type="product_alias",
                entity_id=alias_record.id,
                metadata={
                    "product_id": str(product.id),
                    "previous_alias": previous_alias,
                    "new_alias": cleaned_alias,
                    "normalized_alias": normalized_alias,
                },
            )
            self._commit_with_audit(
                conflict_error=DuplicateProductAliasError(
                    f"Alias '{cleaned_alias}' already exists on this product."
                )
            )
            self._session.refresh(alias_record)

        other_matches = self._repo.find_products_matching_term(
            product.store_id,
            alias_record.normalized_alias,
            active_only=True,
            exclude_product_id=product.id,
        )
        ambiguous_ids = [match.id for match in other_matches]

        return ProductAliasMutationResponse(
            alias=self._to_alias_response(alias_record),
            ambiguous_product_ids=ambiguous_ids,
            has_ambiguous_matches=bool(ambiguous_ids),
        )

    def deactivate_alias(
        self,
        actor: AuthContext,
        product_id: uuid.UUID,
        alias_id: uuid.UUID,
    ) -> ProductAliasResponse:
        """Deactivate a product alias while preserving historical product and alias records."""
        product = self._get_authorized_product(actor, product_id)
        alias_record = self._repo.get_alias_by_id(alias_id, product.id)
        if alias_record is None:
            raise ProductAliasNotFoundError("Product alias was not found.")

        if alias_record.is_active:
            alias_record.is_active = False
            self._audit.record_event(
                store_id=product.store_id,
                actor_id=actor.user_id,
                action="product_alias.deactivated",
                entity_type="product_alias",
                entity_id=alias_record.id,
                metadata={
                    "product_id": str(product.id),
                    "alias": alias_record.alias,
                    "normalized_alias": alias_record.normalized_alias,
                },
            )
            self._commit_with_audit()
            self._session.refresh(alias_record)

        return self._to_alias_response(alias_record)

    def lookup_candidates(
        self,
        actor: AuthContext,
        *,
        query: str,
        store_id_filter: uuid.UUID | None = None,
    ) -> ProductCandidateLookupResponse:
        """Deterministic exact/alias lookup preserving ambiguous candidates without merging."""
        effective_store_id = assert_store_parameter_matches_scope(actor, store_id_filter)
        cleaned_query = clean_display_text(
            query,
            field_name="Lookup query",
            max_length=MAX_ALIAS_LENGTH,
        )
        normalized_query = normalize_catalog_text(cleaned_query)

        candidates = self._repo.find_products_matching_term(
            effective_store_id,
            normalized_query,
            active_only=True,
        )
        is_cashier = actor.role == UserRole.CASHIER
        candidate_count = len(candidates)
        match_status: Literal["no_match", "exact", "ambiguous"]
        if candidate_count == 0:
            match_status = "no_match"
        elif candidate_count == 1:
            match_status = "exact"
        else:
            match_status = "ambiguous"

        return ProductCandidateLookupResponse(
            query=cleaned_query,
            normalized_query=normalized_query,
            match_status=match_status,
            is_ambiguous=candidate_count > 1,
            candidate_count=candidate_count,
            candidates=[
                self._to_product_response(candidate, active_aliases_only=is_cashier)
                for candidate in candidates
            ],
        )
