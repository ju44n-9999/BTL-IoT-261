"""Initial VendoAI schema.

Revision ID: 20261116_0001
Revises:
Create Date: 2026-11-16
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261116_0001"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

UUID = postgresql.UUID(as_uuid=True)
JSON = postgresql.JSONB(astext_type=sa.Text())
TS = sa.DateTime(timezone=True)


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("username", sa.String(64), nullable=False),
        sa.Column("email", sa.String(255), nullable=False),
        sa.Column("password_hash", sa.String(255), nullable=False),
        sa.Column("role", sa.String(16), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", TS, nullable=False),
        sa.Column("updated_at", TS, nullable=False),
        sa.CheckConstraint("role IN ('ADMIN', 'OPERATOR', 'VIEWER')", name="ck_users_role"),
        sa.UniqueConstraint("username", name="uq_users_username"),
        sa.UniqueConstraint("email", name="uq_users_email"),
    )
    op.create_table(
        "refresh_tokens",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("user_id", UUID, sa.ForeignKey("users.id"), nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False),
        sa.Column("expires_at", TS, nullable=False),
        sa.Column("revoked_at", TS, nullable=True),
        sa.Column("created_at", TS, nullable=False),
        sa.UniqueConstraint("token_hash", name="uq_refresh_tokens_token_hash"),
    )
    op.create_index("ix_refresh_tokens_user_id", "refresh_tokens", ["user_id"])
    op.create_table(
        "machines",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("machine_code", sa.String(64), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("location_label", sa.String(200), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("maintenance_mode", sa.Boolean(), nullable=False),
        sa.Column("last_seen_at", TS, nullable=True),
        sa.Column("firmware_version", sa.String(32), nullable=True),
        sa.Column("created_at", TS, nullable=False),
        sa.Column("updated_at", TS, nullable=False),
        sa.CheckConstraint(
            "status IN ('ONLINE', 'OFFLINE', 'MAINTENANCE', 'ERROR')",
            name="ck_machines_status",
        ),
        sa.UniqueConstraint("machine_code", name="uq_machines_machine_code"),
    )
    op.create_table(
        "devices",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("machine_id", UUID, sa.ForeignKey("machines.id"), nullable=False),
        sa.Column("device_code", sa.String(64), nullable=False),
        sa.Column("device_type", sa.String(32), nullable=False),
        sa.Column("connection_type", sa.String(16), nullable=False),
        sa.Column("firmware_version", sa.String(32), nullable=True),
        sa.Column("auth_token_hash", sa.String(64), nullable=True),
        sa.Column("last_seen_at", TS, nullable=True),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("created_at", TS, nullable=False),
        sa.Column("updated_at", TS, nullable=False),
        sa.CheckConstraint("device_type IN ('SENSOR_NODE', 'CONTROL_NODE')", name="ck_devices_type"),
        sa.CheckConstraint("status IN ('ONLINE', 'OFFLINE', 'ERROR')", name="ck_devices_status"),
        sa.UniqueConstraint("device_code", name="uq_devices_device_code"),
    )
    op.create_index("ix_devices_machine_id", "devices", ["machine_id"])
    op.create_table(
        "products",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("sku", sa.String(64), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("price", sa.Numeric(12, 2), nullable=False),
        sa.Column("image_url", sa.String(500), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", TS, nullable=False),
        sa.Column("updated_at", TS, nullable=False),
        sa.UniqueConstraint("sku", name="uq_products_sku"),
    )
    op.create_table(
        "slots",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("machine_id", UUID, sa.ForeignKey("machines.id"), nullable=False),
        sa.Column("slot_code", sa.String(16), nullable=False),
        sa.Column("product_id", UUID, sa.ForeignKey("products.id"), nullable=True),
        sa.Column("capacity", sa.Integer(), nullable=False),
        sa.Column("current_stock", sa.Integer(), nullable=False),
        sa.Column("low_stock_threshold", sa.Integer(), nullable=False),
        sa.Column("is_enabled", sa.Boolean(), nullable=False),
        sa.Column("locked", sa.Boolean(), nullable=False),
        sa.Column("created_at", TS, nullable=False),
        sa.Column("updated_at", TS, nullable=False),
        sa.CheckConstraint("capacity > 0", name="ck_slots_capacity_pos"),
        sa.CheckConstraint("current_stock >= 0", name="ck_slots_stock_nonneg"),
        sa.CheckConstraint("current_stock <= capacity", name="ck_slots_stock_capacity"),
        sa.CheckConstraint("low_stock_threshold >= 0", name="ck_slots_threshold"),
        sa.UniqueConstraint("machine_id", "slot_code", name="uq_slots_machine_slot"),
    )
    op.create_index("ix_slots_machine_id", "slots", ["machine_id"])
    op.create_index("ix_slots_product_id", "slots", ["product_id"])
    op.create_table(
        "dispense_transactions",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("transaction_code", sa.String(64), nullable=False),
        sa.Column("request_id", sa.String(64), nullable=False),
        sa.Column("machine_id", UUID, sa.ForeignKey("machines.id"), nullable=False),
        sa.Column("slot_id", UUID, sa.ForeignKey("slots.id"), nullable=False),
        sa.Column("product_id", UUID, sa.ForeignKey("products.id"), nullable=True),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("requested_at", TS, nullable=False),
        sa.Column("started_at", TS, nullable=True),
        sa.Column("completed_at", TS, nullable=True),
        sa.Column("failure_reason", sa.String(255), nullable=True),
        sa.Column("command_id", sa.String(64), nullable=False),
        sa.Column("retry_count", sa.Integer(), nullable=False),
        sa.Column("stock_decremented", sa.Boolean(), nullable=False),
        sa.Column("result_payload", JSON, nullable=True),
        sa.Column("source", sa.String(16), nullable=False),
        sa.Column("requested_by", sa.String(64), nullable=True),
        sa.Column("correlation_id", sa.String(64), nullable=True),
        sa.Column("created_at", TS, nullable=False),
        sa.Column("updated_at", TS, nullable=False),
        sa.CheckConstraint(
            "status IN ('PENDING', 'DISPATCHED', 'IN_PROGRESS', 'SUCCESS', 'FAILED', 'TIMEOUT', 'CANCELLED', 'UNKNOWN')",
            name="ck_dispense_status",
        ),
        sa.UniqueConstraint("transaction_code", name="uq_dispense_transactions_transaction_code"),
        sa.UniqueConstraint("request_id", name="uq_dispense_transactions_request_id"),
        sa.UniqueConstraint("command_id", name="uq_dispense_transactions_command_id"),
    )
    op.create_index("ix_dispense_transactions_machine_id", "dispense_transactions", ["machine_id"])
    op.create_index("ix_dispense_transactions_slot_id", "dispense_transactions", ["slot_id"])
    op.create_index(
        "uq_dispense_inflight_slot",
        "dispense_transactions",
        ["slot_id"],
        unique=True,
        postgresql_where=sa.text("status IN ('PENDING', 'DISPATCHED', 'IN_PROGRESS')"),
    )
    op.create_table(
        "device_commands",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("command_id", sa.String(64), nullable=False),
        sa.Column("machine_id", UUID, sa.ForeignKey("machines.id"), nullable=False),
        sa.Column("device_id", UUID, sa.ForeignKey("devices.id"), nullable=True),
        sa.Column("transaction_id", UUID, sa.ForeignKey("dispense_transactions.id"), nullable=True),
        sa.Column("action", sa.String(32), nullable=False),
        sa.Column("payload", JSON, nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("source", sa.String(16), nullable=False),
        sa.Column("sent_at", TS, nullable=True),
        sa.Column("acked_at", TS, nullable=True),
        sa.Column("completed_at", TS, nullable=True),
        sa.Column("created_at", TS, nullable=False),
        sa.UniqueConstraint("command_id", name="uq_device_commands_command_id"),
    )
    op.create_index("ix_device_commands_machine_id", "device_commands", ["machine_id"])
    op.create_table(
        "telemetry",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("machine_id", UUID, sa.ForeignKey("machines.id"), nullable=False),
        sa.Column("device_id", UUID, sa.ForeignKey("devices.id"), nullable=True),
        sa.Column("telemetry_type", sa.String(64), nullable=False),
        sa.Column("payload", JSON, nullable=False),
        sa.Column("device_timestamp", TS, nullable=True),
        sa.Column("received_at", TS, nullable=False),
    )
    op.create_index("ix_telemetry_machine_received", "telemetry", ["machine_id", "received_at"])
    op.create_index("ix_telemetry_type", "telemetry", ["telemetry_type"])
    op.create_table(
        "alerts",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("machine_id", UUID, sa.ForeignKey("machines.id"), nullable=False),
        sa.Column("slot_id", UUID, sa.ForeignKey("slots.id"), nullable=True),
        sa.Column("alert_type", sa.String(64), nullable=False),
        sa.Column("severity", sa.String(16), nullable=False),
        sa.Column("message", sa.String(500), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("source", sa.String(16), nullable=False),
        sa.Column("dedupe_key", sa.String(120), nullable=False),
        sa.Column("created_at", TS, nullable=False),
        sa.Column("acknowledged_at", TS, nullable=True),
        sa.Column("acknowledged_by", UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("resolved_at", TS, nullable=True),
        sa.CheckConstraint("severity IN ('INFO', 'WARNING', 'CRITICAL')", name="ck_alerts_severity"),
        sa.CheckConstraint("status IN ('OPEN', 'ACKNOWLEDGED', 'RESOLVED')", name="ck_alerts_status"),
    )
    op.create_index("ix_alerts_machine_id", "alerts", ["machine_id"])
    op.create_index(
        "uq_open_alert_dedupe",
        "alerts",
        ["dedupe_key"],
        unique=True,
        postgresql_where=sa.text("status <> 'RESOLVED'"),
    )
    op.create_table(
        "ai_predictions",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("machine_id", UUID, sa.ForeignKey("machines.id"), nullable=False),
        sa.Column("transaction_id", UUID, sa.ForeignKey("dispense_transactions.id"), nullable=True),
        sa.Column("model_name", sa.String(64), nullable=False),
        sa.Column("model_version", sa.String(32), nullable=False),
        sa.Column("prediction", sa.String(64), nullable=False),
        sa.Column("confidence", sa.Float(), nullable=False),
        sa.Column("inference_latency_ms", sa.Float(), nullable=False),
        sa.Column("source", sa.String(16), nullable=False),
        sa.Column("features", JSON, nullable=True),
        sa.Column("created_at", TS, nullable=False),
    )
    op.create_index("ix_ai_predictions_machine_id", "ai_predictions", ["machine_id"])
    op.create_table(
        "firmware_releases",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("device_type", sa.String(32), nullable=False),
        sa.Column("version", sa.String(32), nullable=False),
        sa.Column("checksum", sa.String(64), nullable=False),
        sa.Column("storage_path", sa.String(500), nullable=False),
        sa.Column("file_size", sa.Integer(), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("is_revoked", sa.Boolean(), nullable=False),
        sa.Column("created_at", TS, nullable=False),
        sa.UniqueConstraint("device_type", "version", name="uq_firmware_device_version"),
    )
    op.create_table(
        "ota_jobs",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("release_id", UUID, sa.ForeignKey("firmware_releases.id"), nullable=False),
        sa.Column("device_id", UUID, sa.ForeignKey("devices.id"), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("progress_percent", sa.Integer(), nullable=False),
        sa.Column("error_message", sa.String(500), nullable=True),
        sa.Column("started_at", TS, nullable=True),
        sa.Column("completed_at", TS, nullable=True),
        sa.Column("created_at", TS, nullable=False),
        sa.Column("updated_at", TS, nullable=False),
        sa.CheckConstraint(
            "status IN ('CREATED', 'PENDING', 'DOWNLOADING', 'VERIFYING', 'INSTALLING', 'REBOOTING', 'SUCCESS', 'FAILED')",
            name="ck_ota_status",
        ),
    )
    op.create_index("ix_ota_jobs_release_id", "ota_jobs", ["release_id"])
    op.create_index("ix_ota_jobs_device_id", "ota_jobs", ["device_id"])
    op.create_table(
        "audit_logs",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("actor_user_id", UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("actor_label", sa.String(64), nullable=False),
        sa.Column("action", sa.String(64), nullable=False),
        sa.Column("entity_type", sa.String(64), nullable=False),
        sa.Column("entity_id", sa.String(64), nullable=True),
        sa.Column("detail", JSON, nullable=True),
        sa.Column("correlation_id", sa.String(64), nullable=True),
        sa.Column("created_at", TS, nullable=False),
    )
    op.create_index("ix_audit_created", "audit_logs", ["created_at"])
    op.create_table(
        "sync_outbox",
        sa.Column("id", UUID, primary_key=True),
        sa.Column("destination", sa.String(32), nullable=False),
        sa.Column("aggregate_type", sa.String(64), nullable=False),
        sa.Column("aggregate_id", sa.String(64), nullable=True),
        sa.Column("payload", JSON, nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("last_error", sa.String(500), nullable=True),
        sa.Column("created_at", TS, nullable=False),
        sa.Column("sent_at", TS, nullable=True),
    )
    op.create_index("ix_outbox_status_created", "sync_outbox", ["status", "created_at"])
    op.create_table(
        "processed_messages",
        sa.Column("message_id", sa.String(64), primary_key=True),
        sa.Column("topic", sa.String(200), nullable=False),
        sa.Column("received_at", TS, nullable=False),
    )


def downgrade() -> None:
    for name in (
        "processed_messages",
        "sync_outbox",
        "audit_logs",
        "ota_jobs",
        "firmware_releases",
        "ai_predictions",
        "alerts",
        "telemetry",
        "device_commands",
        "dispense_transactions",
        "slots",
        "products",
        "devices",
        "machines",
        "refresh_tokens",
        "users",
    ):
        op.drop_table(name)
