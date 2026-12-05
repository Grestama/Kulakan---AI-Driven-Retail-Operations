r"""Development-ONLY sample store/catalog seed utility (strictly blocked outside development).

Safety invariants:
- Refuses to execute unless `APP_ENV=development` (never touches staging or production).
- Never embeds hardcoded production administrator passwords — prompts interactively via `getpass`.
- Never downloads or executes any AI model or paid external API.
- Idempotent by store name & normalized product names.

Usage (from backend/ with APP_ENV=development):
    .\.venv\Scripts\python.exe -m scripts.seed_dev_data --email owner@dev.kulakan.id
"""

import argparse
import getpass
import sys
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config.settings import get_settings
from app.core.security.password import hash_password, normalize_email, validate_password_policy
from app.core.security.permissions import UserRole
from app.db.models import (
    InventoryBatch,
    Product,
    ProductAlias,
    Store,
    Supplier,
    User,
)
from app.db.session import DatabaseManager
from app.modules.products.validators import normalize_catalog_text


def seed_development_store(
    session: Session,
    *,
    store_name: str,
    owner_email: str,
    owner_name: str,
    password: str,
) -> dict[str, str]:
    """Create a minimal development-only store, owner, sample products, supplier & batch."""
    normalized_email = normalize_email(owner_email)
    validate_password_policy(password)

    store = session.scalars(select(Store).where(Store.name == store_name)).first()
    if store is None:
        store = Store(name=store_name, status="active")
        session.add(store)
        session.flush()

    owner = session.scalars(select(User).where(User.email == normalized_email)).first()
    if owner is None:
        owner = User(
            store_id=store.id,
            email=normalized_email,
            full_name=owner_name.strip(),
            password_hash=hash_password(password),
            role=UserRole.STORE_OWNER.value,
            is_active=True,
        )
        session.add(owner)
        session.flush()

    supplier = session.scalars(
        select(Supplier).where(
            Supplier.store_id == store.id, Supplier.supplier_code == "SUP-DEV-01"
        )
    ).first()
    if supplier is None:
        supplier = Supplier(
            store_id=store.id,
            supplier_code="SUP-DEV-01",
            name="UMKM Bakpia Sentosa (Dev)",
            normalized_name=normalize_catalog_text("UMKM Bakpia Sentosa Dev"),
            contact_person="Ibu Sari",
            phone="081200000001",
            cooperation_status="active",
        )
        session.add(supplier)
        session.flush()

    sample_products = [
        (
            "Bakpia Pathok Original",
            "Makanan",
            "kotak",
            Decimal("25000.00"),
            ["bakpia ori", "bakpia"],
        ),
        (
            "Keripik Singkong Balado",
            "Camilan",
            "bungkus",
            Decimal("15000.00"),
            ["keripik", "singkong"],
        ),
    ]
    created_products = 0
    for name, category, unit, price, aliases in sample_products:
        norm = normalize_catalog_text(name)
        product = session.scalars(
            select(Product).where(Product.store_id == store.id, Product.normalized_name == norm)
        ).first()
        if product is None:
            product = Product(
                store_id=store.id,
                name=name,
                normalized_name=norm,
                category=category,
                unit=unit,
                sale_price=price,
                status="active",
                shelf_life_days=14,
            )
            session.add(product)
            session.flush()
            created_products += 1

            for alias in aliases:
                session.add(
                    ProductAlias(
                        product_id=product.id,
                        alias=alias,
                        normalized_alias=normalize_catalog_text(alias),
                        is_active=True,
                    )
                )

            session.add(
                InventoryBatch(
                    store_id=store.id,
                    product_id=product.id,
                    supplier_id=supplier.id,
                    batch_code=f"BCH-DEV-{created_products:03d}",
                    source_type="store_owned",
                    product_name_snapshot=product.name,
                    unit_snapshot=product.unit,
                    received_at=datetime.now(UTC),
                    initial_quantity=25,
                    remaining_quantity=25,
                    unit_cost=price * Decimal("0.60"),
                    expiry_date=date.today() + timedelta(days=14),
                    expiration_status="known",
                    status="active",
                )
            )

    session.commit()
    return {
        "store_id": str(store.id),
        "store_name": store.name,
        "owner_email": owner.email,
        "created_products": str(created_products),
    }


def main(argv: list[str] | None = None) -> int:
    """Entrypoint enforcing strict APP_ENV=development isolation."""
    settings = get_settings()
    if settings.app_env != "development":
        print(
            f"Refusing to run development seed script in APP_ENV='{settings.app_env}'. "
            "Use scripts.provision_initial_accounts for staging/production provisioning.",
            file=sys.stderr,
        )
        return 2

    parser = argparse.ArgumentParser(
        description="Seed sample development data (STRICTLY APP_ENV=development only)."
    )
    parser.add_argument("--store-name", default="Toko Oleh-Oleh Kulakan (Dev)")
    parser.add_argument("--email", required=True, help="Development store_owner email")
    parser.add_argument("--full-name", default="Owner Development")
    args = parser.parse_args(argv)

    password = getpass.getpass("Development owner password (min 8 chars, letters + digits): ")
    confirm = getpass.getpass("Confirm password: ")
    if password != confirm:
        print("Error: Password confirmation does not match.", file=sys.stderr)
        return 1

    db_manager = DatabaseManager(settings)
    try:
        with db_manager.session_factory() as session:
            result = seed_development_store(
                session,
                store_name=args.store_name,
                owner_email=args.email,
                owner_name=args.full_name,
                password=password,
            )
            print(f"Development seed complete: {result}")
        return 0
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    finally:
        db_manager.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
