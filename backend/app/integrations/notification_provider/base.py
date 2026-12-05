"""Swappable notification delivery provider abstraction (PRD Layer 4)."""

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class NotificationDeliveryResult:
    """Result returned by a notification delivery channel adapter."""

    channel: str
    delivered: bool
    detail: str | None = None


class NotificationDeliveryProvider(ABC):
    """Abstract provider interface keeping in-app persistence decoupled from external channels."""

    channel_name: str

    @abstractmethod
    def deliver(
        self,
        *,
        recipient_user_id: str,
        title: str,
        message: str,
        metadata: dict[str, Any] | None = None,
    ) -> NotificationDeliveryResult:
        """Deliver a notification payload through this channel."""
