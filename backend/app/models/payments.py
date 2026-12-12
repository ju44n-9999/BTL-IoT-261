"""Sandbox purchase orders, simulated credits and durable screen messages."""
import uuid
from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, ForeignKey, Index, Integer, Numeric, String, Uuid, text
from sqlalchemy.orm import Mapped, mapped_column

from app.models.entities import Base, PayloadJSON, _uuid
from app.utils.time import utcnow


class PurchaseOrder(Base):
    __tablename__ = "purchase_orders"
    __table_args__ = (
        CheckConstraint("amount > 0", name="ck_order_amount"),
        CheckConstraint("method = 'BANK_TRANSFER' AND currency = 'VND' AND sandbox = true", name="ck_order_sandbox_method"),
        CheckConstraint("status IN ('WAITING_PAYMENT','PAID','DISPENSING','COMPLETED','EXPIRED','CANCELLED','REVIEW_REQUIRED','REFUND_REQUIRED','REFUNDED','SIMULATED_COMPLETED')", name="ck_order_status"),
        CheckConstraint("payment_status IN ('UNPAID','PAID')", name="ck_order_payment"),
        CheckConstraint("refund_status IN ('NONE','REQUIRED','REFUNDED')", name="ck_order_refund"),
        Index("uq_purchase_waiting_machine", "machine_id", unique=True,
            postgresql_where=text("status = 'WAITING_PAYMENT'"), sqlite_where=text("status = 'WAITING_PAYMENT'")),
    )
    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=_uuid)
    customer_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("users.id"), index=True)
    request_id: Mapped[str] = mapped_column(String(64), unique=True)
    code: Mapped[str] = mapped_column(String(32), unique=True)
    machine_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("machines.id"), index=True)
    slot_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("slots.id"), index=True)
    product_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("products.id"))
    product_facts_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    product_name: Mapped[str] = mapped_column(String(120))
    amount: Mapped[int] = mapped_column(Numeric(12, 0))
    currency: Mapped[str] = mapped_column(String(3), default="VND")
    method: Mapped[str] = mapped_column(String(20), default="BANK_TRANSFER")
    sandbox: Mapped[bool] = mapped_column(Boolean, default=True)
    reference: Mapped[str] = mapped_column(String(40), unique=True)
    qr_text: Mapped[str] = mapped_column(String(1000))
    status: Mapped[str] = mapped_column(String(24), default="WAITING_PAYMENT", index=True)
    payment_status: Mapped[str] = mapped_column(String(16), default="UNPAID")
    refund_status: Mapped[str] = mapped_column(String(16), default="NONE")
    dispense_transaction_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), ForeignKey("dispense_transactions.id"), unique=True)
    revision: Mapped[int] = mapped_column(Integer, default=1)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class SandboxTransfer(Base):
    __tablename__ = "sandbox_transfers"
    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=_uuid)
    transfer_id: Mapped[str] = mapped_column(String(64), unique=True)
    order_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("purchase_orders.id"), index=True)
    amount: Mapped[int] = mapped_column(Numeric(12, 0))
    reference: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(24))
    requires_refund: Mapped[bool] = mapped_column(Boolean, default=False)
    refund_reference: Mapped[str | None] = mapped_column(String(64), unique=True)
    refunded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class OrderDisplayMessage(Base):
    __tablename__ = "order_display_messages"
    id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), primary_key=True, default=_uuid)
    order_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), ForeignKey("purchase_orders.id"), index=True)
    revision: Mapped[int] = mapped_column(Integer)
    topic: Mapped[str] = mapped_column(String(200))
    payload: Mapped[dict] = mapped_column(PayloadJSON)
    status: Mapped[str] = mapped_column(String(16), default="PENDING", index=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    next_attempt_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
