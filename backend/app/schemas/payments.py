from datetime import datetime
from decimal import Decimal
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class OrderIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    machine_id: str = Field(min_length=1, max_length=64)
    slot_code: str = Field(min_length=1, max_length=16)
    request_id: str = Field(min_length=1, max_length=64)
    method: Literal["BANK_TRANSFER"] = "BANK_TRANSFER"
    expected_price: Decimal | None = Field(default=None,ge=0,le=1000000,decimal_places=2)
    expected_product_id: UUID | None = None
    expected_product_facts_hash: str | None = Field(default=None,pattern="^[0-9a-f]{64}$")


class OrderOut(BaseModel):
    id: UUID
    code: str
    sandbox: bool = True
    method: str
    machine_id: str
    slot_code: str
    product_name: str
    amount: int
    currency: str
    reference: str
    qr_text: str
    qr_svg_url: str
    status: str
    payment_status: str
    refund_status: str
    dispense_transaction_id: UUID | None
    dispense_status: str | None
    dispense_failure_reason: str | None = None
    revision: int
    expires_at: datetime
    created_at: datetime


class TransferIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    transfer_id: str = Field(min_length=1, max_length=64)
    amount: int = Field(strict=True, gt=0, le=1_000_000_000)
    reference: str = Field(min_length=1, max_length=64)
    method: Literal["BANK_TRANSFER"] = "BANK_TRANSFER"
    currency: Literal["VND"] = "VND"


class TransferOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    transfer_id: str
    order_id: UUID
    amount: int
    reference: str
    status: str
    requires_refund: bool
    refund_reference: str | None
    refunded_at: datetime | None


class RefundIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    refund_reference: str = Field(min_length=1, max_length=64)
