"""Add terminal sandbox demo outcomes without decrementing physical stock."""
from alembic import op
import sqlalchemy as sa
revision = "20261212_0009"
down_revision = "20261205_0008"
branch_labels = None
depends_on = None
OLD_TX = "status IN ('PENDING','DISPATCHED','IN_PROGRESS','SUCCESS','FAILED','TIMEOUT','CANCELLED','UNKNOWN')"
NEW_TX = OLD_TX[:-1] + ",'SIMULATED_SUCCESS')"
OLD_ORDER = "status IN ('WAITING_PAYMENT','PAID','DISPENSING','COMPLETED','EXPIRED','CANCELLED','REVIEW_REQUIRED','REFUND_REQUIRED','REFUNDED')"
NEW_ORDER = OLD_ORDER[:-1] + ",'SIMULATED_COMPLETED')"
def change(table, name, expression, width=None):
    with op.batch_alter_table(table) as batch:
        batch.drop_constraint(name, type_="check")
        batch.create_check_constraint(name, expression)
        if width:
            batch.alter_column("status", type_=sa.String(width), existing_nullable=False)
def upgrade():
    change("dispense_transactions", "ck_dispense_status", NEW_TX, 32)
    change("purchase_orders", "ck_order_status", NEW_ORDER)
def downgrade():
    op.execute(sa.text("UPDATE purchase_orders SET status='REVIEW_REQUIRED' WHERE status='SIMULATED_COMPLETED'"))
    op.execute(sa.text("UPDATE dispense_transactions SET status='UNKNOWN' WHERE status='SIMULATED_SUCCESS'"))
    change("purchase_orders", "ck_order_status", OLD_ORDER)
    change("dispense_transactions", "ck_dispense_status", OLD_TX, 16)
