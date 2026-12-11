"""Pydantic v2 schemas for Cashier Shift Management (/api/v1/shifts/*)."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.modules.pos.schemas import SaleResponse

ShiftStatus = Literal["open", "closed"]


class OpenShiftRequest(BaseModel):
    """Request payload to open a new cashier shift with opening cash float."""

    model_config = ConfigDict(extra="forbid")

    opening_cash: Decimal = Field(
        default=Decimal("0.00"),
        ge=Decimal("0.00"),
        max_digits=12,
        decimal_places=2,
    )
    opening_notes: str | None = Field(default=None, max_length=500)


class CloseShiftRequest(BaseModel):
    """Request payload to close an active shift with physical cash drawer count."""

    model_config = ConfigDict(extra="forbid")

    actual_cash: Decimal = Field(..., ge=Decimal("0.00"), max_digits=12, decimal_places=2)
    closing_notes: str | None = Field(default=None, max_length=500)


class CashierShiftResponse(BaseModel):
    """Serialized cashier shift state with cash vs QRIS totals and variance."""

    id: uuid.UUID
    store_id: uuid.UUID
    cashier_id: uuid.UUID
    cashier_name: str
    shift_number: str
    status: ShiftStatus
    opened_at: datetime
    closed_at: datetime | None
    opening_cash: Decimal
    cash_sales_total: Decimal
    qris_sales_total: Decimal
    expected_cash: Decimal | None
    actual_cash: Decimal | None
    cash_variance: Decimal | None
    total_transactions_count: int
    pending_transactions_count: int = 0
    opening_notes: str | None = None
    closing_notes: str | None = None
    created_at: datetime
    updated_at: datetime


class CashierShiftDetailResponse(BaseModel):
    """Detailed cashier shift view including non-draft sales linked to the shift."""

    shift: CashierShiftResponse
    sales: list[SaleResponse]


class CashierShiftListResponse(BaseModel):
    """Paginated list of cashier shifts."""

    items: list[CashierShiftResponse]
    total: int
    offset: int
    limit: int
