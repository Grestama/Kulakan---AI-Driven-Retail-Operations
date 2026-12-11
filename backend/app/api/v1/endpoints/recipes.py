"""Version 1 Recipe Management endpoints (/api/v1/recipes/* — Phase 6)."""

import uuid

from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.security.dependencies import (
    AuthContext,
    require_permissions,
    require_store_scope,
)
from app.core.security.permissions import Permission
from app.modules.kitchen.recipe_service import RecipeService
from app.modules.kitchen.schemas import (
    ActivateRecipeRequest,
    ArchiveRecipeRequest,
    CreateRecipeRequest,
    CreateRecipeVersionRequest,
    MenuRecipeOverviewResponse,
    RecipeListResponse,
    RecipeResponse,
    RecipeStatus,
    RecipeValidationResponse,
    UpdateDraftRecipeRequest,
)
from app.modules.products.validators import ProductCatalogType
from app.shared.dependencies.database import get_db_session

router = APIRouter()

_require_recipe_read = require_permissions(Permission.INVENTORY_READ)
_require_recipe_manage = require_permissions(Permission.RECIPES_MANAGE)


@router.get(
    "/overview",
    response_model=MenuRecipeOverviewResponse,
    dependencies=[Depends(require_store_scope)],
)
def get_recipe_overview(
    catalog_type: ProductCatalogType | None = Query(default=None),
    search: str | None = Query(default=None, max_length=200),
    store_id: uuid.UUID | None = Query(default=None),
    actor: AuthContext = Depends(_require_recipe_read),
    db: Session = Depends(get_db_session),
) -> MenuRecipeOverviewResponse:
    """List store products/menus with recipe status (active/draft_incomplete/unconfigured)."""
    return RecipeService(db).get_recipe_status_overview(
        actor,
        catalog_type=catalog_type,
        search=search,
        store_id=store_id,
    )


@router.get(
    "",
    response_model=RecipeListResponse,
    dependencies=[Depends(require_store_scope)],
)
def list_recipes(
    menu_product_id: uuid.UUID | None = Query(default=None),
    recipe_status: RecipeStatus | None = Query(default=None, alias="status"),
    store_id: uuid.UUID | None = Query(default=None),
    offset: int = Query(default=0, ge=0),
    limit: int = Query(default=50, ge=1, le=200),
    actor: AuthContext = Depends(_require_recipe_read),
    db: Session = Depends(get_db_session),
) -> RecipeListResponse:
    return RecipeService(db).list_recipes(
        actor,
        menu_product_id=menu_product_id,
        status=recipe_status,
        store_id=store_id,
        offset=offset,
        limit=limit,
    )


@router.post(
    "",
    response_model=RecipeResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_store_scope)],
)
def create_recipe(
    payload: CreateRecipeRequest,
    actor: AuthContext = Depends(_require_recipe_manage),
    db: Session = Depends(get_db_session),
) -> RecipeResponse:
    return RecipeService(db).create_recipe(actor, payload)


@router.get(
    "/{recipe_id}",
    response_model=RecipeResponse,
    dependencies=[Depends(require_store_scope)],
)
def get_recipe(
    recipe_id: uuid.UUID,
    actor: AuthContext = Depends(_require_recipe_read),
    db: Session = Depends(get_db_session),
) -> RecipeResponse:
    return RecipeService(db).get_recipe(actor, recipe_id)


@router.patch(
    "/{recipe_id}",
    response_model=RecipeResponse,
    dependencies=[Depends(require_store_scope)],
)
def update_draft_recipe(
    recipe_id: uuid.UUID,
    payload: UpdateDraftRecipeRequest,
    actor: AuthContext = Depends(_require_recipe_manage),
    db: Session = Depends(get_db_session),
) -> RecipeResponse:
    return RecipeService(db).update_draft_recipe(actor, recipe_id, payload)


@router.post(
    "/{recipe_id}/validate",
    response_model=RecipeValidationResponse,
    dependencies=[Depends(require_store_scope)],
)
def validate_recipe(
    recipe_id: uuid.UUID,
    actor: AuthContext = Depends(_require_recipe_read),
    db: Session = Depends(get_db_session),
) -> RecipeValidationResponse:
    return RecipeService(db).validate_recipe(actor, recipe_id)


@router.post(
    "/{recipe_id}/activate",
    response_model=RecipeResponse,
    dependencies=[Depends(require_store_scope)],
)
def activate_recipe(
    recipe_id: uuid.UUID,
    payload: ActivateRecipeRequest | None = None,
    actor: AuthContext = Depends(_require_recipe_manage),
    db: Session = Depends(get_db_session),
) -> RecipeResponse:
    return RecipeService(db).activate_recipe(actor, recipe_id, payload)


@router.post(
    "/{recipe_id}/new-version",
    response_model=RecipeResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_store_scope)],
)
def create_new_recipe_version(
    recipe_id: uuid.UUID,
    payload: CreateRecipeVersionRequest,
    actor: AuthContext = Depends(_require_recipe_manage),
    db: Session = Depends(get_db_session),
) -> RecipeResponse:
    return RecipeService(db).create_new_version(actor, recipe_id, payload)


@router.post(
    "/{recipe_id}/archive",
    response_model=RecipeResponse,
    dependencies=[Depends(require_store_scope)],
)
def archive_recipe(
    recipe_id: uuid.UUID,
    payload: ArchiveRecipeRequest | None = None,
    actor: AuthContext = Depends(_require_recipe_manage),
    db: Session = Depends(get_db_session),
) -> RecipeResponse:
    return RecipeService(db).archive_recipe(actor, recipe_id, payload)
