"""Pydantic schemas for Dual-Mode WhatsApp Delivery Chatbot & Demo Simulator."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.modules.shipments.schemas import ShipmentResponse


class WhatsAppConfigResponse(BaseModel):
    """Non-secret runtime WhatsApp mode status exposed to authenticated UMKM staff."""

    mode: Literal["demo", "production"]
    demo_mode_enabled: bool
    production_webhook_configured: bool
    webhook_callback_path: str = "/api/v1/whatsapp/webhook"


class DemoSimulateInboundRequest(BaseModel):
    """UMKM Demo Simulator request mirroring an inbound WhatsApp supplier message."""

    model_config = ConfigDict(extra="forbid")

    supplier_id: uuid.UUID
    sender_phone: str | None = Field(default=None, max_length=32)
    message_text: str = Field(min_length=1, max_length=2000)


class DemoResetSessionRequest(BaseModel):
    """Reset the demo chatbot state for a supplier."""

    model_config = ConfigDict(extra="forbid")

    supplier_id: uuid.UUID


class WhatsAppMessageLogItem(BaseModel):
    """Chat message item returned for the interactive simulator history."""

    id: uuid.UUID
    direction: Literal["inbound", "outbound"]
    sender_phone_e164: str
    message_text: str
    channel_mode: Literal["demo", "production"]
    signature_verified: bool
    processing_status: str
    shipment_id: uuid.UUID | None
    created_at: datetime


class DemoSimulationResponse(BaseModel):
    """Result of executing one turn inside the isolated Demo WhatsApp Chatbot."""

    session_state: str
    is_demo: bool = True
    supplier_id: uuid.UUID
    supplier_name: str
    sender_phone_e164: str
    reply_text: str
    draft_items: list[dict[str, Any]] = Field(default_factory=list)
    shipment: ShipmentResponse | None = None
    messages: list[WhatsAppMessageLogItem] = Field(default_factory=list)


class ProductionWebhookAckResponse(BaseModel):
    """Safe acknowledgement returned to Meta WhatsApp Cloud API webhooks."""

    status: Literal["ok"] = "ok"
    processed_count: int
    duplicate_count: int
    unverified_count: int
