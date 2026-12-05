r"""Safe CLI utility for provisioning initial system_admin and store_owner accounts.

Usage (from backend/):
    .\.venv\Scripts\python.exe -m scripts.provision_initial_accounts create-system-admin \
        --email admin@kulakan.id --full-name "Platform Admin"
    .\.venv\Scripts\python.exe -m scripts.provision_initial_accounts create-store-owner \
        --store-name "Toko Maju" --email owner@tokomaju.id --full-name "Budi Santoso"
"""

import argparse
import getpass
import sys

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config.settings import get_settings
from app.core.security.password import hash_password, normalize_email, validate_password_policy
from app.core.security.permissions import UserRole
from app.db.models.store import Store
from app.db.models.user import User
from app.db.session import DatabaseManager
from app.shared.exceptions.base import ConflictError, ValidationAppError


def provision_system_admin(
    session: Session,
    *,
    email: str,
    full_name: str,
    password: str,
) -> User:
    """Provision an initial platform system_admin account safely."""
    cleaned_name = full_name.strip()
    if not cleaned_name:
        raise ValidationAppError("Full name cannot be blank.")
    normalized_email = normalize_email(email)
    validate_password_policy(password)

    existing = session.scalars(select(User).where(User.email == normalized_email)).first()
    if existing is not None:
        raise ConflictError(f"User with email '{normalized_email}' already exists.")

    user = User(
        store_id=None,
        email=normalized_email,
        full_name=cleaned_name,
        password_hash=hash_password(password),
        role=UserRole.SYSTEM_ADMIN.value,
        is_active=True,
    )
    session.add(user)
    session.commit()
    session.refresh(user)
    return user


def provision_store_and_owner(
    session: Session,
    *,
    store_name: str,
    email: str,
    full_name: str,
    password: str,
) -> tuple[Store, User]:
    """Provision an initial active Store and its store_owner account atomically."""
    cleaned_store_name = store_name.strip()
    cleaned_full_name = full_name.strip()
    if not cleaned_store_name:
        raise ValidationAppError("Store name cannot be blank.")
    if not cleaned_full_name:
        raise ValidationAppError("Full name cannot be blank.")

    normalized_email = normalize_email(email)
    validate_password_policy(password)

    existing = session.scalars(select(User).where(User.email == normalized_email)).first()
    if existing is not None:
        raise ConflictError(f"User with email '{normalized_email}' already exists.")

    store = Store(name=cleaned_store_name, status="active")
    session.add(store)
    session.flush()

    owner = User(
        store_id=store.id,
        email=normalized_email,
        full_name=cleaned_full_name,
        password_hash=hash_password(password),
        role=UserRole.STORE_OWNER.value,
        is_active=True,
    )
    session.add(owner)
    session.commit()
    session.refresh(store)
    session.refresh(owner)
    return store, owner


def _prompt_password() -> str:
    password = getpass.getpass("Password (min 8 chars, letters + digits): ")
    confirm = getpass.getpass("Confirm password: ")
    if password != confirm:
        raise ValidationAppError("Password confirmation does not match.")
    validate_password_policy(password)
    return password


def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint for interactive initial account provisioning."""
    parser = argparse.ArgumentParser(
        description="Kulakan controlled initial account provisioning CLI."
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    admin_parser = subparsers.add_parser(
        "create-system-admin",
        help="Create an initial platform system_admin account.",
    )
    admin_parser.add_argument("--email", required=True, help="Administrator email address")
    admin_parser.add_argument("--full-name", required=True, help="Administrator full name")

    owner_parser = subparsers.add_parser(
        "create-store-owner",
        help="Create an initial active store and its store_owner account.",
    )
    owner_parser.add_argument("--store-name", required=True, help="Initial store name")
    owner_parser.add_argument("--email", required=True, help="Store owner email address")
    owner_parser.add_argument("--full-name", required=True, help="Store owner full name")

    args = parser.parse_args(argv)
    settings = get_settings()
    db_manager = DatabaseManager(settings)
    try:
        password = _prompt_password()
        with db_manager.session_factory() as session:
            if args.command == "create-system-admin":
                user = provision_system_admin(
                    session,
                    email=args.email,
                    full_name=args.full_name,
                    password=password,
                )
                print(f"Provisioned system_admin id={user.id} email={user.email}")
            elif args.command == "create-store-owner":
                store, owner = provision_store_and_owner(
                    session,
                    store_name=args.store_name,
                    email=args.email,
                    full_name=args.full_name,
                    password=password,
                )
                print(
                    f"Provisioned store id={store.id} ('{store.name}') "
                    f"and store_owner id={owner.id} email={owner.email}"
                )
        return 0
    except Exception as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    finally:
        db_manager.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
