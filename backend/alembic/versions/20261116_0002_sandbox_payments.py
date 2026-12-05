"""Sandbox bank-transfer orders and durable firmware display messages."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = "20261116_0002"
down_revision = "20261116_0001"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("purchase_orders",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("request_id", sa.String(64), nullable=False, unique=True),
        sa.Column("code", sa.String(32), nullable=False, unique=True),
        sa.Column("machine_id", sa.Uuid(), sa.ForeignKey("machines.id"), nullable=False),
        sa.Column("slot_id", sa.Uuid(), sa.ForeignKey("slots.id"), nullable=False),
        sa.Column("product_id", sa.Uuid(), sa.ForeignKey("products.id"), nullable=False),
        sa.Column("product_name", sa.String(120), nullable=False),
        sa.Column("amount", sa.Numeric(12, 0), nullable=False),
        sa.Column("currency", sa.String(3), nullable=False),
        sa.Column("method", sa.String(20), nullable=False),
        sa.Column("sandbox", sa.Boolean(), nullable=False),
        sa.Column("reference", sa.String(40), nullable=False, unique=True),
        sa.Column("qr_text", sa.String(1000), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("payment_status", sa.String(16), nullable=False),
        sa.Column("refund_status", sa.String(16), nullable=False),
        sa.Column("dispense_transaction_id", sa.Uuid(), sa.ForeignKey("dispense_transactions.id"), unique=True),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("paid_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("amount > 0", name="ck_order_amount"),
        sa.CheckConstraint("method = 'BANK_TRANSFER' AND currency = 'VND' AND sandbox = true", name="ck_order_sandbox_method"),
        sa.CheckConstraint("status IN ('WAITING_PAYMENT','PAID','DISPENSING','COMPLETED','EXPIRED','CANCELLED','REVIEW_REQUIRED','REFUND_REQUIRED','REFUNDED')", name="ck_order_status"),
        sa.CheckConstraint("payment_status IN ('UNPAID','PAID')", name="ck_order_payment"),
        sa.CheckConstraint("refund_status IN ('NONE','REQUIRED','REFUNDED')", name="ck_order_refund"),
    )
    for column in ["machine_id", "slot_id", "status", "expires_at"]:
        op.create_index(f"ix_purchase_orders_{column}", "purchase_orders", [column])
    op.create_index("uq_purchase_waiting_machine", "purchase_orders", ["machine_id"], unique=True,
        postgresql_where=sa.text("status = 'WAITING_PAYMENT'"), sqlite_where=sa.text("status = 'WAITING_PAYMENT'"))
    op.create_table("sandbox_transfers",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("transfer_id", sa.String(64), nullable=False, unique=True),
        sa.Column("order_id", sa.Uuid(), sa.ForeignKey("purchase_orders.id"), nullable=False),
        sa.Column("amount", sa.Numeric(12, 0), nullable=False),
        sa.Column("reference", sa.String(64), nullable=False),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("requires_refund", sa.Boolean(), nullable=False),
        sa.Column("refund_reference", sa.String(64), unique=True),
        sa.Column("refunded_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_sandbox_transfers_order_id", "sandbox_transfers", ["order_id"])
    op.create_table("order_display_messages",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("order_id", sa.Uuid(), sa.ForeignKey("purchase_orders.id"), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("topic", sa.String(200), nullable=False),
        sa.Column("payload", sa.JSON().with_variant(postgresql.JSONB(), "postgresql"), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_order_display_messages_order_id", "order_display_messages", ["order_id"])
    op.create_index("ix_order_display_messages_status", "order_display_messages", ["status"])


def downgrade():
    op.drop_table("order_display_messages")
    op.drop_table("sandbox_transfers")
    op.drop_table("purchase_orders")
