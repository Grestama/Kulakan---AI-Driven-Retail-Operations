"""Database repository for persistent Notifications and recipient lookups."""

import uuid
from datetime import datetime

from sqlalchemy import case, func, or_, select, update
from sqlalchemy.orm import Session

from app.core.security.dependencies import get_cached_store
from app.core.security.permissions import UserRole
from app.db.models.notification import Notification
from app.db.models.store import Store
from app.db.models.supplier import Supplier
from app.db.models.user import User
from app.modules.notifications.enums import NotificationSeverity, NotificationType


class NotificationRepository:
    """Data-access layer for store-scoped, recipient-scoped notifications."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def get_store_by_id(self, store_id: uuid.UUID) -> Store | None:
        return get_cached_store(self._session, store_id)

    def list_active_stores(self) -> list[Store]:
        stmt = select(Store).where(Store.status == "active").order_by(Store.created_at.asc())
        return list(self._session.scalars(stmt).all())

    def list_active_store_users_by_roles(
        self,
        *,
        store_id: uuid.UUID,
        roles: tuple[UserRole, ...],
    ) -> list[User]:
        role_values = [r.value for r in roles]
        stmt = (
            select(User)
            .where(
                User.store_id == store_id,
                User.is_active.is_(True),
                User.role.in_(role_values),
            )
            .order_by(User.created_at.asc())
        )
        return list(self._session.scalars(stmt).all())

    def get_active_supplier_user(self, supplier_id: uuid.UUID) -> User | None:
        stmt = (
            select(User)
            .join(Supplier, Supplier.user_id == User.id)
            .where(
                Supplier.id == supplier_id,
                Supplier.cooperation_status == "active",
                User.is_active.is_(True),
                User.role == UserRole.SUPPLIER.value,
            )
        )
        return self._session.scalars(stmt).first()

    def list_active_supplier_users_by_ids(
        self,
        supplier_ids: list[uuid.UUID],
    ) -> dict[uuid.UUID, User]:
        """Batch-load active supplier user accounts mapped by supplier_id in one query."""
        unique_ids = list(dict.fromkeys(supplier_ids))
        if not unique_ids:
            return {}
        stmt = (
            select(Supplier.id, User)
            .join(Supplier, Supplier.user_id == User.id)
            .where(
                Supplier.id.in_(unique_ids),
                Supplier.cooperation_status == "active",
                User.is_active.is_(True),
                User.role == UserRole.SUPPLIER.value,
            )
        )
        resolved: dict[uuid.UUID, User] = {}
        for sup_id, user in self._session.execute(stmt).all():
            resolved.setdefault(sup_id, user)
        return resolved

    def get_by_id(self, notification_id: uuid.UUID) -> Notification | None:
        return self._session.get(Notification, notification_id)

    def get_active_by_dedup_key(
        self,
        *,
        store_id: uuid.UUID,
        recipient_user_id: uuid.UUID,
        deduplication_key: str,
    ) -> Notification | None:
        stmt = select(Notification).where(
            Notification.store_id == store_id,
            Notification.recipient_user_id == recipient_user_id,
            Notification.deduplication_key == deduplication_key,
            Notification.resolved_at.is_(None),
        )
        return self._session.scalars(stmt).first()

    def list_active_for_store_types(
        self,
        *,
        store_id: uuid.UUID,
        notification_types: tuple[NotificationType, ...],
    ) -> list[Notification]:
        type_vals = [t.value for t in notification_types]
        stmt = select(Notification).where(
            Notification.store_id == store_id,
            Notification.notification_type.in_(type_vals),
            Notification.resolved_at.is_(None),
        )
        return list(self._session.scalars(stmt).all())

    def list_recipient_notifications(
        self,
        *,
        store_id: uuid.UUID,
        recipient_user_id: uuid.UUID,
        notification_type: NotificationType | None = None,
        severity: NotificationSeverity | None = None,
        is_read: bool | None = None,
        is_resolved: bool | None = None,
        start_utc: datetime | None = None,
        end_utc: datetime | None = None,
        offset: int = 0,
        limit: int = 50,
    ) -> tuple[list[Notification], int, int]:
        """Return ``(items, filtered_total, recipient_unread_count)`` newest first."""
        filters = [
            Notification.store_id == store_id,
            Notification.recipient_user_id == recipient_user_id,
        ]
        if notification_type is not None:
            filters.append(Notification.notification_type == notification_type.value)
        if severity is not None:
            filters.append(Notification.severity == severity.value)
        if is_read is not None:
            filters.append(Notification.is_read.is_(is_read))
        if is_resolved is True:
            filters.append(Notification.resolved_at.is_not(None))
        elif is_resolved is False:
            filters.append(Notification.resolved_at.is_(None))
        if start_utc is not None:
            filters.append(Notification.created_at >= start_utc)
        if end_utc is not None:
            filters.append(Notification.created_at < end_utc)

        total = int(self._session.scalar(select(func.count(Notification.id)).where(*filters)) or 0)
        unread_count = int(
            self._session.scalar(
                select(func.count(Notification.id)).where(
                    Notification.store_id == store_id,
                    Notification.recipient_user_id == recipient_user_id,
                    Notification.is_read.is_(False),
                )
            )
            or 0
        )
        stmt = (
            select(Notification)
            .where(*filters)
            .order_by(Notification.created_at.desc(), Notification.id.desc())
            .offset(offset)
            .limit(limit)
        )
        items = list(self._session.scalars(stmt).all())
        return items, total, unread_count

    def get_unread_breakdown(
        self,
        *,
        store_id: uuid.UUID,
        recipient_user_id: uuid.UUID,
    ) -> tuple[int, int, dict[str, int], dict[str, int]]:
        """Return ``(unread_count, unresolved_count, unread_by_type, unread_by_severity)``."""
        is_unresolved_col = case((Notification.resolved_at.is_(None), 1), else_=0)
        rows = self._session.execute(
            select(
                Notification.notification_type,
                Notification.severity,
                Notification.is_read,
                is_unresolved_col,
                func.count(Notification.id),
            )
            .where(
                Notification.store_id == store_id,
                Notification.recipient_user_id == recipient_user_id,
                or_(
                    Notification.is_read.is_(False),
                    Notification.resolved_at.is_(None),
                ),
            )
            .group_by(
                Notification.notification_type,
                Notification.severity,
                Notification.is_read,
                is_unresolved_col,
            )
        ).all()

        unread_total = 0
        unresolved_count = 0
        by_type: dict[str, int] = {}
        by_severity: dict[str, int] = {}
        for n_type, sev, is_read, is_unresolved, cnt in rows:
            c = int(cnt)
            if not is_read:
                unread_total += c
                by_type[str(n_type)] = by_type.get(str(n_type), 0) + c
                by_severity[str(sev)] = by_severity.get(str(sev), 0) + c
            if is_unresolved:
                unresolved_count += c

        return unread_total, unresolved_count, by_type, by_severity

    def mark_all_as_read(
        self,
        *,
        store_id: uuid.UUID,
        recipient_user_id: uuid.UUID,
        read_at: datetime,
    ) -> int:
        """Mark all unread notifications of this exact user in this store as read."""
        stmt = (
            update(Notification)
            .where(
                Notification.store_id == store_id,
                Notification.recipient_user_id == recipient_user_id,
                Notification.is_read.is_(False),
            )
            .values(is_read=True, read_at=read_at, updated_at=read_at)
        )
        result = self._session.execute(stmt)
        return int(result.rowcount or 0)
