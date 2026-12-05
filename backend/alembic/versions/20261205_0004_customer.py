"""Customer role and checkout ownership."""
from alembic import op
import sqlalchemy as sa
revision = "20261205_0004"
down_revision = "20261116_0003"
branch_labels = None
depends_on = None

def upgrade():
    with op.batch_alter_table("users") as batch:
        batch.drop_constraint("ck_users_role", type_="check")
        batch.create_check_constraint("ck_users_role", "role IN ('ADMIN','OPERATOR','VIEWER','CUSTOMER')")
    with op.batch_alter_table("purchase_orders") as batch:
        batch.add_column(sa.Column("customer_id", sa.Uuid(), nullable=True))
        batch.create_foreign_key("fk_order_customer", "users", ["customer_id"], ["id"])
        batch.create_index("ix_purchase_orders_customer_id", ["customer_id"])

def downgrade():
    raise RuntimeError("Customer ownership migration requires explicit data migration before downgrade")
