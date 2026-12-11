"""Database repository for user management and store-owner invariants."""

import uuid

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.security.permissions import UserRole
from app.db.models.store import Store
from app.db.models.user import User
from app.db.repositories.base import BaseRepository


class UserRepository(BaseRepository[User]):
    """Data access operations for controlled user administration."""

    def __init__(self, session: Session) -> None:
        super().__init__(session, User)

    def get_by_email(self, normalized_email: str) -> User | None:
        """Fetch a user account by normalized email."""
        stmt = select(User).where(User.email == normalized_email)
        return self.session.scalars(stmt).first()

    def get_store_by_id(self, store_id: uuid.UUID) -> Store | None:
        """Fetch a Store tenant record by ID."""
        return self.session.get(Store, store_id)

    def list_users(
        self,
        *,
        store_id: uuid.UUID | None = None,
        role: UserRole | None = None,
        is_active: bool | None = None,
        offset: int = 0,
        limit: int = 50,
    ) -> tuple[list[User], int]:
        """Return paginated users matching the authorized filters plus total count."""
        filters = []
        if store_id is not None:
            filters.append(User.store_id == store_id)
        if role is not None:
            filters.append(User.role == role.value)
        if is_active is not None:
            filters.append(User.is_active == is_active)

        count_stmt = select(func.count()).select_from(User)
        data_stmt = select(User)
        if filters:
            count_stmt = count_stmt.where(*filters)
            data_stmt = data_stmt.where(*filters)

        total = int(self.session.scalar(count_stmt) or 0)
        items = list(
            self.session.scalars(
                data_stmt.order_by(User.created_at.asc(), User.email.asc())
                .offset(offset)
                .limit(limit)
            ).all()
        )
        return items, total

    def count_active_store_owners(self, store_id: uuid.UUID) -> int:
        """Count active store_owner accounts belonging to the given store."""
        stmt = (
            select(func.count())
            .select_from(User)
            .where(
                User.store_id == store_id,
                User.role == UserRole.STORE_OWNER.value,
                User.is_active.is_(True),
            )
        )
        return int(self.session.scalar(stmt) or 0)

    def count_active_system_admins(self) -> int:
        """Count active platform-level system_admin accounts."""
        stmt = (
            select(func.count())
            .select_from(User)
            .where(
                User.role == UserRole.SYSTEM_ADMIN.value,
                User.is_active.is_(True),
            )
        )
        return int(self.session.scalar(stmt) or 0)

    def count_by_store_and_role(
        self,
        store_id: uuid.UUID,
        role: UserRole,
        *,
        active_only: bool = True,
        exclude_user_id: uuid.UUID | None = None,
    ) -> int:
        """Count store-bound users for a given role, optionally filtered to active accounts."""
        filters = [
            User.store_id == store_id,
            User.role == role.value,
        ]
        if active_only:
            filters.append(User.is_active.is_(True))
        if exclude_user_id is not None:
            filters.append(User.id != exclude_user_id)
        stmt = select(func.count()).select_from(User).where(*filters)
        return int(self.session.scalar(stmt) or 0)
