"""Versioned Recipe Management & Unit Validation Service (Phase 6 Sections C, D, E)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.core.security.dependencies import (
    AuthContext,
    assert_same_store,
    assert_store_parameter_matches_scope,
)
from app.core.security.permissions import Permission
from app.core.security.tokens import ensure_utc
from app.db.models.product import Product
from app.db.models.recipe import Recipe, RecipeIngredient
from app.modules.audit.service import AuditService
from app.modules.inventory.exceptions import InvalidInventoryDataError
from app.modules.inventory.units import (
    convert_quantity_exact_decimal,
    resolve_exact_conversion_factor,
)
from app.modules.kitchen.schemas import (
    ActivateRecipeRequest,
    ArchiveRecipeRequest,
    CreateRecipeRequest,
    CreateRecipeVersionRequest,
    MenuRecipeOverviewResponse,
    MenuRecipeStatusItem,
    RecipeIngredientInput,
    RecipeIngredientResponse,
    RecipeListResponse,
    RecipeResponse,
    RecipeStatus,
    RecipeValidationResponse,
    UpdateDraftRecipeRequest,
)
from app.modules.products.validators import (
    ProductCatalogType,
    ProductStatus,
    clean_display_text,
)
from app.shared.exceptions.base import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
    ValidationAppError,
)


def _generate_change_note(note: str | None) -> str | None:
    if note is None or not note.strip():
        return None
    return clean_display_text(note, field_name="Catatan resep", max_length=500)


class RecipeService:
    """Manages versioned, unit-validated recipes mapping sellable menus to raw ingredients."""

    def __init__(self, session: Session) -> None:
        self._session = session
        self._audit = AuditService(session)

    @staticmethod
    def _require_read(actor: AuthContext) -> None:
        if not actor.has_permission(Permission.INVENTORY_READ):
            raise ForbiddenError("Insufficient permissions to view recipe records.")

    @staticmethod
    def _require_manage(actor: AuthContext) -> None:
        if not actor.has_permission(Permission.RECIPES_MANAGE):
            raise ForbiddenError("Insufficient permissions to manage recipes.")

    def _get_recipe_model(self, recipe_id: uuid.UUID) -> Recipe | None:
        stmt = (
            select(Recipe)
            .options(
                selectinload(Recipe.menu_product),
                selectinload(Recipe.ingredients).selectinload(RecipeIngredient.ingredient_product),
            )
            .where(Recipe.id == recipe_id)
        )
        return self._session.scalars(stmt).first()

    def _commit_with_audit(self, *, conflict_msg: str = "Konflik data resep.") -> None:
        try:
            self._session.commit()
        except IntegrityError as exc:
            self._session.rollback()
            self._audit.discard_pending_events()
            raise ConflictError(conflict_msg) from exc
        except Exception:
            self._session.rollback()
            self._audit.discard_pending_events()
            raise
        self._audit.emit_committed_events()

    def _evaluate_recipe_model(
        self,
        recipe: Recipe,
    ) -> tuple[bool, list[str], list[str], list[RecipeIngredientResponse]]:
        errors: list[str] = []
        warnings: list[str] = []
        serialized_ingredients: list[RecipeIngredientResponse] = []

        if recipe.menu_product is None:
            errors.append("Menu katalog terkait tidak ditemukan.")
        elif recipe.menu_product.status != ProductStatus.ACTIVE.value:
            errors.append(f"Menu '{recipe.menu_product.name}' berstatus tidak aktif.")

        if Decimal(recipe.output_quantity) <= Decimal("0"):
            errors.append("Kuantitas output resep harus lebih dari 0.")

        if not recipe.ingredients:
            errors.append("Resep belum memiliki komposisi bahan baku (minimal 1 bahan).")

        for ri in recipe.ingredients:
            ing = ri.ingredient_product
            ing_name = ing.name if ing is not None else "Bahan Tidak Ditemukan"
            ing_unit = ing.unit if ing is not None else "-"
            ing_status = ing.status if ing is not None else "missing"

            factor: Decimal | None = None
            is_compatible = False
            unit_warning: str | None = None
            is_frac_single = False

            if ing is None:
                unit_warning = "Produk bahan baku tidak ditemukan di katalog."
                errors.append(f"Baris #{ri.line_number}: produk bahan baku hilang.")
            elif ing.id == recipe.menu_product_id:
                unit_warning = "Menu tidak boleh mereferensikan dirinya sendiri sebagai bahan."
                errors.append(f"{ing.name}: bahan baku tidak boleh sama dengan menu.")
            else:
                if ing.status != ProductStatus.ACTIVE.value:
                    errors.append(f"Bahan '{ing.name}' berstatus tidak aktif.")
                try:
                    factor = resolve_exact_conversion_factor(
                        ri.unit,
                        ing.unit,
                        pack_size=ri.pack_size,
                    )
                    is_compatible = True
                    # Check whether 1 output unit produces fractional base unit
                    single_qty = Decimal(ri.quantity) / Decimal(recipe.output_quantity)
                    base_single, _ = convert_quantity_exact_decimal(
                        single_qty,
                        ri.unit,
                        ing.unit,
                        pack_size=ri.pack_size,
                    )
                    if base_single != base_single.to_integral_value():
                        is_frac_single = True
                        unit_warning = (
                            f"1 {recipe.output_unit} membutuhkan "
                            f"{base_single.normalize()} {ing.unit} (pecahan pada satuan dasar). "
                            "Pemotongan otomatis hanya berhasil jika total penjualan "
                            "menghasilkan bilangan bulat pada satuan dasar."
                        )
                        warnings.append(f"{ing.name}: {unit_warning}")
                except InvalidInventoryDataError as exc:
                    unit_warning = exc.message
                    errors.append(f"{ing.name}: {exc.message}")

            serialized_ingredients.append(
                RecipeIngredientResponse(
                    id=ri.id,
                    recipe_id=ri.recipe_id,
                    ingredient_product_id=ri.ingredient_product_id,
                    ingredient_name=ing_name,
                    ingredient_base_unit=ing_unit,
                    ingredient_status=ing_status,
                    line_number=ri.line_number,
                    quantity=Decimal(ri.quantity),
                    unit=ri.unit,
                    pack_size=Decimal(ri.pack_size) if ri.pack_size is not None else None,
                    conversion_factor=factor,
                    is_unit_compatible=is_compatible,
                    unit_warning=unit_warning,
                    is_fractional_per_single_output=is_frac_single,
                    preparation_notes=ri.preparation_notes,
                )
            )

        is_complete = len(errors) == 0 and len(recipe.ingredients) > 0
        return is_complete, errors, warnings, serialized_ingredients

    def _serialize_recipe(self, recipe: Recipe) -> RecipeResponse:
        is_complete, errors, warnings, ing_dtos = self._evaluate_recipe_model(recipe)
        menu = recipe.menu_product
        return RecipeResponse(
            id=recipe.id,
            store_id=recipe.store_id,
            menu_product_id=recipe.menu_product_id,
            menu_name=menu.name if menu is not None else "Menu",
            menu_catalog_type=(
                getattr(menu, "catalog_type", None) or ProductCatalogType.STANDARD.value
            )
            if menu is not None
            else ProductCatalogType.STANDARD.value,
            menu_unit=menu.unit if menu is not None else "porsi",
            recipe_version=recipe.recipe_version,
            output_quantity=Decimal(recipe.output_quantity),
            output_unit=recipe.output_unit,
            effective_from=ensure_utc(recipe.effective_from),
            effective_until=ensure_utc(recipe.effective_until)
            if recipe.effective_until is not None
            else None,
            status=RecipeStatus(recipe.status),
            change_note=recipe.change_note,
            is_complete=is_complete,
            validation_errors=errors,
            validation_warnings=warnings,
            ingredients=ing_dtos,
            created_by=recipe.created_by,
            updated_by=recipe.updated_by,
            activated_by=recipe.activated_by,
            activated_at=ensure_utc(recipe.activated_at)
            if recipe.activated_at is not None
            else None,
            created_at=ensure_utc(recipe.created_at),
            updated_at=ensure_utc(recipe.updated_at),
        )

    def _prepare_ingredient_rows(
        self,
        store_id: uuid.UUID,
        menu_product_id: uuid.UUID,
        items: list[RecipeIngredientInput],
    ) -> list[dict[str, object]]:
        seen_ids: set[uuid.UUID] = set()
        prepared: list[dict[str, object]] = []
        for idx, item in enumerate(items, start=1):
            if item.ingredient_product_id == menu_product_id:
                raise ValidationAppError(
                    "Menu tidak dapat menggunakan dirinya sendiri sebagai bahan baku."
                )
            if item.ingredient_product_id in seen_ids:
                raise ValidationAppError(
                    "Bahan baku duplikat dalam satu resep; gabungkan takaran pada satu baris."
                )
            seen_ids.add(item.ingredient_product_id)

            ing = self._session.get(Product, item.ingredient_product_id)
            if ing is None:
                raise NotFoundError(f"Bahan baku baris #{idx} tidak ditemukan di katalog.")
            if ing.store_id != store_id:
                raise ForbiddenError("Cross-tenant ingredient assignment is prohibited.")
            if ing.status != ProductStatus.ACTIVE.value:
                raise ValidationAppError(
                    f"Bahan baku '{ing.name}' tidak aktif dan tidak dapat dipakai dalam resep."
                )
            cleaned_unit = clean_display_text(
                item.unit, field_name="Satuan bahan resep", max_length=50
            ).lower()
            # Ensure unit is compatible with ingredient catalog base unit immediately
            resolve_exact_conversion_factor(
                cleaned_unit,
                ing.unit,
                pack_size=item.pack_size,
            )
            notes = (
                clean_display_text(
                    item.preparation_notes, field_name="Catatan persiapan", max_length=500
                )
                if item.preparation_notes and item.preparation_notes.strip()
                else None
            )
            prepared.append(
                {
                    "store_id": store_id,
                    "ingredient_product_id": ing.id,
                    "line_number": idx,
                    "quantity": Decimal(item.quantity).quantize(Decimal("0.001")),
                    "unit": cleaned_unit,
                    "pack_size": (
                        Decimal(item.pack_size).quantize(Decimal("0.001"))
                        if item.pack_size is not None
                        else None
                    ),
                    "preparation_notes": notes,
                }
            )
        return prepared

    def create_recipe(
        self,
        actor: AuthContext,
        payload: CreateRecipeRequest,
    ) -> RecipeResponse:
        """Create a draft (or immediately activated) recipe version for a catalog menu product."""
        self._require_manage(actor)
        store_id = assert_store_parameter_matches_scope(actor, payload.store_id)

        menu = self._session.get(Product, payload.menu_product_id)
        if menu is None:
            raise NotFoundError("Produk/menu katalog tidak ditemukan.")
        assert_same_store(actor, menu.store_id)

        max_ver = int(
            self._session.scalar(
                select(func.max(Recipe.recipe_version)).where(
                    Recipe.store_id == store_id,
                    Recipe.menu_product_id == menu.id,
                )
            )
            or 0
        )
        next_ver = max_ver + 1

        output_unit = clean_display_text(
            payload.output_unit, field_name="Satuan output resep", max_length=50
        ).lower()
        effective_from = (
            ensure_utc(payload.effective_from)
            if payload.effective_from is not None
            else datetime.now(UTC)
        )
        prepared_ings = self._prepare_ingredient_rows(store_id, menu.id, payload.ingredients)

        recipe = Recipe(
            store_id=store_id,
            menu_product_id=menu.id,
            recipe_version=next_ver,
            output_quantity=Decimal(payload.output_quantity).quantize(Decimal("0.001")),
            output_unit=output_unit,
            effective_from=effective_from,
            effective_until=None,
            status=RecipeStatus.DRAFT.value,
            change_note=_generate_change_note(payload.change_note),
            is_complete=len(prepared_ings) > 0,
            created_by=actor.user_id,
            updated_by=actor.user_id,
        )
        self._session.add(recipe)
        self._session.flush()

        for row in prepared_ings:
            self._session.add(RecipeIngredient(recipe_id=recipe.id, **row))
        self._session.flush()

        loaded = self._get_recipe_model(recipe.id)
        assert loaded is not None
        is_complete, errors, _warnings, _dtos = self._evaluate_recipe_model(loaded)
        loaded.is_complete = is_complete

        if payload.activate_immediately:
            if not is_complete or errors:
                self._session.rollback()
                raise ValidationAppError(
                    "Resep belum lengkap atau memiliki ketidaksesuaian satuan sehingga belum "
                    f"dapat diaktifkan: {'; '.join(errors)}"
                )
            self._activate_in_tx(actor, loaded, effective_from=effective_from)

        self._audit.record_event(
            store_id=store_id,
            actor_id=actor.user_id,
            actor_role=actor.role.value,
            action="recipe.created",
            entity_type="recipe",
            entity_id=loaded.id,
            metadata={
                "menu_product_id": str(menu.id),
                "recipe_version": loaded.recipe_version,
                "status": loaded.status,
                "ingredient_count": len(loaded.ingredients),
            },
        )
        self._commit_with_audit(conflict_msg="Versi resep ganda terdeteksi pada menu ini.")
        self._session.expire_all()
        refreshed = self._get_recipe_model(loaded.id)
        assert refreshed is not None
        return self._serialize_recipe(refreshed)

    def _activate_in_tx(
        self,
        actor: AuthContext,
        recipe: Recipe,
        *,
        effective_from: datetime,
    ) -> None:
        now = datetime.now(UTC)
        # Supersede any existing active version cleanly BEFORE promoting new active version
        existing_active = list(
            self._session.scalars(
                select(Recipe).where(
                    Recipe.store_id == recipe.store_id,
                    Recipe.menu_product_id == recipe.menu_product_id,
                    Recipe.status == RecipeStatus.ACTIVE.value,
                    Recipe.id != recipe.id,
                )
            ).all()
        )
        for prev in existing_active:
            prev_from = ensure_utc(prev.effective_from)
            if effective_from < prev_from:
                raise ValidationAppError(
                    "Tanggal berlaku versi resep baru tidak boleh lebih awal dari versi aktif "
                    "sebelumnya."
                )
            prev.status = RecipeStatus.SUPERSEDED.value
            prev.effective_until = effective_from
            prev.updated_by = actor.user_id

        self._session.flush()

        recipe.effective_from = effective_from
        recipe.effective_until = None
        recipe.status = RecipeStatus.ACTIVE.value
        recipe.is_complete = True
        recipe.activated_by = actor.user_id
        recipe.activated_at = now
        recipe.updated_by = actor.user_id
        self._session.flush()

    def update_draft_recipe(
        self,
        actor: AuthContext,
        recipe_id: uuid.UUID,
        payload: UpdateDraftRecipeRequest,
    ) -> RecipeResponse:
        """Edit an editable draft recipe; historical active/superseded versions are immutable."""
        self._require_manage(actor)
        recipe = self._get_recipe_model(recipe_id)
        if recipe is None:
            raise NotFoundError("Resep tidak ditemukan.")
        assert_same_store(actor, recipe.store_id)

        if recipe.status != RecipeStatus.DRAFT.value:
            raise ConflictError(
                "Resep berstatus aktif/histori tidak dapat diubah langsung agar jejak konsumsi "
                "transaksi tetap konsisten. Buat versi resep baru."
            )

        if payload.output_quantity is not None:
            recipe.output_quantity = Decimal(payload.output_quantity).quantize(Decimal("0.001"))
        if payload.output_unit is not None:
            recipe.output_unit = clean_display_text(
                payload.output_unit, field_name="Satuan output resep", max_length=50
            ).lower()
        if payload.effective_from is not None:
            recipe.effective_from = ensure_utc(payload.effective_from)
        if payload.change_note is not None:
            recipe.change_note = _generate_change_note(payload.change_note)

        if payload.ingredients is not None:
            prepared_ings = self._prepare_ingredient_rows(
                recipe.store_id, recipe.menu_product_id, payload.ingredients
            )
            recipe.ingredients.clear()
            self._session.flush()
            for row in prepared_ings:
                recipe.ingredients.append(RecipeIngredient(recipe_id=recipe.id, **row))

        self._session.flush()
        is_complete, _errors, _warnings, _dtos = self._evaluate_recipe_model(recipe)
        recipe.is_complete = is_complete
        recipe.updated_by = actor.user_id

        self._audit.record_event(
            store_id=recipe.store_id,
            actor_id=actor.user_id,
            actor_role=actor.role.value,
            action="recipe.draft_updated",
            entity_type="recipe",
            entity_id=recipe.id,
            metadata={"recipe_version": recipe.recipe_version, "is_complete": is_complete},
        )
        self._commit_with_audit()
        self._session.expire_all()
        refreshed = self._get_recipe_model(recipe.id)
        assert refreshed is not None
        return self._serialize_recipe(refreshed)

    def validate_recipe(
        self,
        actor: AuthContext,
        recipe_id: uuid.UUID,
    ) -> RecipeValidationResponse:
        """Validate recipe completeness and exact unit compatibility without activating."""
        self._require_read(actor)
        recipe = self._get_recipe_model(recipe_id)
        if recipe is None:
            raise NotFoundError("Resep tidak ditemukan.")
        assert_same_store(actor, recipe.store_id)

        is_complete, errors, warnings, _dtos = self._evaluate_recipe_model(recipe)
        if recipe.is_complete != is_complete:
            recipe.is_complete = is_complete
            self._session.commit()
            self._session.expire_all()
            recipe = self._get_recipe_model(recipe_id)
            assert recipe is not None

        dto = self._serialize_recipe(recipe)
        return RecipeValidationResponse(
            recipe_id=recipe.id,
            is_valid=is_complete,
            is_complete=is_complete,
            errors=errors,
            warnings=warnings,
            recipe=dto,
        )

    def activate_recipe(
        self,
        actor: AuthContext,
        recipe_id: uuid.UUID,
        payload: ActivateRecipeRequest | None = None,
    ) -> RecipeResponse:
        """Validate and activate a draft recipe version, superseding any prior active version."""
        self._require_manage(actor)
        recipe = self._get_recipe_model(recipe_id)
        if recipe is None:
            raise NotFoundError("Resep tidak ditemukan.")
        assert_same_store(actor, recipe.store_id)

        if recipe.status == RecipeStatus.ACTIVE.value:
            return self._serialize_recipe(recipe)
        if recipe.status != RecipeStatus.DRAFT.value:
            raise ConflictError(
                f"Hanya resep berstatus draft yang dapat diaktifkan (saat ini '{recipe.status}')."
            )

        is_complete, errors, _warnings, _dtos = self._evaluate_recipe_model(recipe)
        if not is_complete or errors:
            raise ValidationAppError(
                "Resep belum lengkap atau memiliki ketidaksesuaian satuan: " + "; ".join(errors)
            )

        effective_from = (
            ensure_utc(payload.effective_from)
            if payload is not None and payload.effective_from is not None
            else datetime.now(UTC)
        )
        if payload is not None and payload.change_note is not None:
            recipe.change_note = _generate_change_note(payload.change_note)

        self._activate_in_tx(actor, recipe, effective_from=effective_from)
        self._audit.record_event(
            store_id=recipe.store_id,
            actor_id=actor.user_id,
            actor_role=actor.role.value,
            action="recipe.activated",
            entity_type="recipe",
            entity_id=recipe.id,
            metadata={
                "menu_product_id": str(recipe.menu_product_id),
                "recipe_version": recipe.recipe_version,
                "effective_from": effective_from.isoformat(),
            },
        )
        self._commit_with_audit(conflict_msg="Menu sudah memiliki versi aktif lain.")
        self._session.expire_all()
        refreshed = self._get_recipe_model(recipe.id)
        assert refreshed is not None
        return self._serialize_recipe(refreshed)

    def create_new_version(
        self,
        actor: AuthContext,
        source_recipe_id: uuid.UUID,
        payload: CreateRecipeVersionRequest,
    ) -> RecipeResponse:
        """Create a new versioned Recipe without altering historical versions."""
        self._require_manage(actor)
        source = self._get_recipe_model(source_recipe_id)
        if source is None:
            raise NotFoundError("Resep sumber tidak ditemukan.")
        assert_same_store(actor, source.store_id)

        ing_inputs = (
            payload.ingredients
            if payload.ingredients is not None
            else [
                RecipeIngredientInput(
                    ingredient_product_id=ri.ingredient_product_id,
                    quantity=Decimal(ri.quantity),
                    unit=ri.unit,
                    pack_size=Decimal(ri.pack_size) if ri.pack_size is not None else None,
                    preparation_notes=ri.preparation_notes,
                )
                for ri in source.ingredients
            ]
        )
        create_req = CreateRecipeRequest(
            menu_product_id=source.menu_product_id,
            output_quantity=(
                payload.output_quantity
                if payload.output_quantity is not None
                else Decimal(source.output_quantity)
            ),
            output_unit=(
                payload.output_unit if payload.output_unit is not None else source.output_unit
            ),
            effective_from=payload.effective_from,
            change_note=(
                payload.change_note
                if payload.change_note is not None
                else f"Revisi dari versi v{source.recipe_version}"
            ),
            activate_immediately=payload.activate_immediately,
            ingredients=ing_inputs,
            store_id=source.store_id,
        )
        return self.create_recipe(actor, create_req)

    def archive_recipe(
        self,
        actor: AuthContext,
        recipe_id: uuid.UUID,
        payload: ArchiveRecipeRequest | None = None,
    ) -> RecipeResponse:
        """Archive a draft or active recipe cleanly without deleting historical consumption."""
        self._require_manage(actor)
        recipe = self._get_recipe_model(recipe_id)
        if recipe is None:
            raise NotFoundError("Resep tidak ditemukan.")
        assert_same_store(actor, recipe.store_id)

        if recipe.status == RecipeStatus.ARCHIVED.value:
            return self._serialize_recipe(recipe)
        if recipe.status == RecipeStatus.SUPERSEDED.value:
            raise ConflictError("Versi resep yang telah tergantikan tidak perlu diarsipkan.")

        now = datetime.now(UTC)
        if recipe.status == RecipeStatus.ACTIVE.value:
            recipe.effective_until = now
        recipe.status = RecipeStatus.ARCHIVED.value
        recipe.updated_by = actor.user_id
        if payload is not None and payload.reason:
            recipe.change_note = _generate_change_note(payload.reason)

        self._audit.record_event(
            store_id=recipe.store_id,
            actor_id=actor.user_id,
            actor_role=actor.role.value,
            action="recipe.archived",
            entity_type="recipe",
            entity_id=recipe.id,
            metadata={"recipe_version": recipe.recipe_version},
        )
        self._commit_with_audit()
        self._session.expire_all()
        refreshed = self._get_recipe_model(recipe.id)
        assert refreshed is not None
        return self._serialize_recipe(refreshed)

    def get_recipe(self, actor: AuthContext, recipe_id: uuid.UUID) -> RecipeResponse:
        self._require_read(actor)
        recipe = self._get_recipe_model(recipe_id)
        if recipe is None:
            raise NotFoundError("Resep tidak ditemukan.")
        assert_same_store(actor, recipe.store_id)
        return self._serialize_recipe(recipe)

    def list_recipes(
        self,
        actor: AuthContext,
        *,
        menu_product_id: uuid.UUID | None = None,
        status: RecipeStatus | None = None,
        store_id: uuid.UUID | None = None,
        offset: int = 0,
        limit: int = 50,
    ) -> RecipeListResponse:
        self._require_read(actor)
        scoped_store = assert_store_parameter_matches_scope(actor, store_id)
        filters = [Recipe.store_id == scoped_store]
        if menu_product_id is not None:
            filters.append(Recipe.menu_product_id == menu_product_id)
        if status is not None:
            filters.append(Recipe.status == status.value)

        total = int(
            self._session.scalar(select(func.count()).select_from(Recipe).where(*filters)) or 0
        )
        rows = list(
            self._session.scalars(
                select(Recipe)
                .options(
                    selectinload(Recipe.menu_product),
                    selectinload(Recipe.ingredients).selectinload(
                        RecipeIngredient.ingredient_product
                    ),
                )
                .where(*filters)
                .order_by(Recipe.menu_product_id.asc(), Recipe.recipe_version.desc())
                .offset(offset)
                .limit(limit)
            ).all()
        )
        return RecipeListResponse(
            items=[self._serialize_recipe(r) for r in rows],
            total=total,
            offset=offset,
            limit=limit,
        )

    def get_recipe_status_overview(
        self,
        actor: AuthContext,
        *,
        catalog_type: ProductCatalogType | None = None,
        search: str | None = None,
        store_id: uuid.UUID | None = None,
    ) -> MenuRecipeOverviewResponse:
        """Return every catalog menu/product together with its explicit recipe readiness status."""
        self._require_read(actor)
        scoped_store = assert_store_parameter_matches_scope(actor, store_id)

        prod_filters = [Product.store_id == scoped_store]
        if catalog_type is not None:
            prod_filters.append(Product.catalog_type == catalog_type.value)
        if search and search.strip():
            term = search.strip().lower()
            prod_filters.append(Product.normalized_name.contains(term, autoescape=True))

        products = list(
            self._session.scalars(
                select(Product)
                .where(*prod_filters)
                .order_by(Product.catalog_type.asc(), Product.name.asc())
            ).all()
        )
        all_recipes = list(
            self._session.scalars(
                select(Recipe)
                .options(
                    selectinload(Recipe.menu_product),
                    selectinload(Recipe.ingredients).selectinload(
                        RecipeIngredient.ingredient_product
                    ),
                )
                .where(Recipe.store_id == scoped_store)
                .order_by(Recipe.recipe_version.desc())
            ).all()
        )
        recipes_by_menu: dict[uuid.UUID, list[Recipe]] = {}
        for r in all_recipes:
            recipes_by_menu.setdefault(r.menu_product_id, []).append(r)

        overview_items: list[MenuRecipeStatusItem] = []
        active_count = 0
        unconfigured_count = 0
        incomplete_draft_count = 0

        for prod in products:
            versions = recipes_by_menu.get(prod.id, [])
            active_rec = next((r for r in versions if r.status == RecipeStatus.ACTIVE.value), None)
            draft_rec = next((r for r in versions if r.status == RecipeStatus.DRAFT.value), None)
            archived_only = (
                bool(versions)
                and active_rec is None
                and draft_rec is None
                and all(r.status == RecipeStatus.ARCHIVED.value for r in versions)
            )
            c_type = getattr(prod, "catalog_type", None) or ProductCatalogType.STANDARD.value

            # Exclude pure 'ingredient' SKUs unless they actually have recipes configured
            if (
                c_type == ProductCatalogType.INGREDIENT.value
                and not versions
                and catalog_type is None
            ):
                continue

            warnings: list[str] = []
            if active_rec is not None:
                is_comp, errs, warns, _ = self._evaluate_recipe_model(active_rec)
                rec_status = "active" if is_comp else "draft_incomplete"
                warnings.extend(errs + warns)
                ing_cnt = len(active_rec.ingredients)
                ready = is_comp
                if ready:
                    active_count += 1
                else:
                    incomplete_draft_count += 1
            elif draft_rec is not None:
                _c, errs, warns, _ = self._evaluate_recipe_model(draft_rec)
                rec_status = "draft_incomplete"
                warnings.extend(errs + warns)
                ing_cnt = len(draft_rec.ingredients)
                ready = False
                incomplete_draft_count += 1
            elif archived_only:
                rec_status = "archived"
                ing_cnt = 0
                ready = False
            else:
                rec_status = "recipe_not_configured"
                ing_cnt = 0
                ready = False
                if c_type == ProductCatalogType.MENU.value:
                    unconfigured_count += 1

            overview_items.append(
                MenuRecipeStatusItem(
                    menu_product_id=prod.id,
                    menu_name=prod.name,
                    category=prod.category,
                    catalog_type=c_type,
                    product_status=prod.status,
                    recipe_status=rec_status,  # type: ignore[arg-type]
                    active_recipe_id=active_rec.id if active_rec else None,
                    active_version=active_rec.recipe_version if active_rec else None,
                    draft_recipe_id=draft_rec.id if draft_rec else None,
                    ingredient_count=ing_cnt,
                    total_versions=len(versions),
                    is_ready_for_consumption=ready,
                    warnings=warnings,
                )
            )

        return MenuRecipeOverviewResponse(
            items=overview_items,
            total=len(overview_items),
            configured_active_count=active_count,
            unconfigured_count=unconfigured_count,
            incomplete_draft_count=incomplete_draft_count,
        )

    def resolve_effective_recipe_model(
        self,
        *,
        store_id: uuid.UUID,
        menu_product_id: uuid.UUID,
        at_timestamp: datetime,
    ) -> Recipe | None:
        """Resolve the historical/active recipe version valid at ``at_timestamp`` safely."""
        target_ts = ensure_utc(at_timestamp)
        candidates = list(
            self._session.scalars(
                select(Recipe)
                .options(
                    selectinload(Recipe.menu_product),
                    selectinload(Recipe.ingredients).selectinload(
                        RecipeIngredient.ingredient_product
                    ),
                )
                .where(
                    Recipe.store_id == store_id,
                    Recipe.menu_product_id == menu_product_id,
                    Recipe.status.in_([RecipeStatus.ACTIVE.value, RecipeStatus.SUPERSEDED.value]),
                )
                .order_by(Recipe.recipe_version.desc())
            ).all()
        )
        for rec in candidates:
            eff_from = ensure_utc(rec.effective_from)
            eff_until = ensure_utc(rec.effective_until) if rec.effective_until is not None else None
            if eff_from <= target_ts and (eff_until is None or target_ts < eff_until):
                return rec
        return None

    def get_recipe_or_menu_product_ids(
        self,
        *,
        store_id: uuid.UUID,
        product_ids: list[uuid.UUID],
        at_timestamp: datetime,
    ) -> set[uuid.UUID]:
        """Return subset of ``product_ids`` governed by recipes or marked as ``menu``."""
        unique_ids = list(dict.fromkeys(product_ids))
        if not unique_ids:
            return set()
        products = list(
            self._session.scalars(
                select(Product).where(
                    Product.store_id == store_id,
                    Product.id.in_(unique_ids),
                )
            ).all()
        )
        governed: set[uuid.UUID] = {
            p.id
            for p in products
            if getattr(p, "catalog_type", None) == ProductCatalogType.MENU.value
        }
        remaining = [pid for pid in unique_ids if pid not in governed]
        for pid in remaining:
            if (
                self.resolve_effective_recipe_model(
                    store_id=store_id,
                    menu_product_id=pid,
                    at_timestamp=at_timestamp,
                )
                is not None
            ):
                governed.add(pid)
        return governed
