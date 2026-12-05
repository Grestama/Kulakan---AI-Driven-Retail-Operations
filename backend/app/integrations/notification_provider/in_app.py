"""Default persistent in-app notification delivery adapter (zero paid external deps)."""

from typing import Any

from app.integrations.notification_provider.base import (
    NotificationDeliveryProvider,
    NotificationDeliveryResult,
)


class InAppNotificationProvider(NotificationDeliveryProvider):
    """In-app notification channel backed by PostgreSQL ``notifications`` persistence."""

    channel_name = "in_app"

    def deliver(
        self,
        *,
        recipient_user_id: str,
        title: str,
        message: str,
        metadata: dict[str, Any] | None = None,
    ) -> NotificationDeliveryResult:
        _ = (recipient_user_id, title, message, metadata)
        return NotificationDeliveryResult(
            channel=self.channel_name,
            delivered=True,
            detail="Persisted for in-app notification inbox.",
        )
