"""Notification delivery provider adapters (in-app default; extensible for future channels)."""

from app.integrations.notification_provider.base import (
    NotificationDeliveryProvider,
    NotificationDeliveryResult,
)
from app.integrations.notification_provider.in_app import InAppNotificationProvider

__all__ = [
    "InAppNotificationProvider",
    "NotificationDeliveryProvider",
    "NotificationDeliveryResult",
]
