"""Label-backed product facts for the local AI shopping advisor."""
from alembic import op
import sqlalchemy as sa
revision="20261205_0006"
down_revision="20261205_0005"
branch_labels=None
depends_on=None

def upgrade():
    with op.batch_alter_table("products") as batch:
        batch.add_column(sa.Column("category",sa.String(16),nullable=True))
        batch.add_column(sa.Column("volume_ml",sa.Integer(),nullable=True))
        batch.add_column(sa.Column("sugar_g",sa.Numeric(8,2),nullable=True))
        batch.add_column(sa.Column("caffeine_mg",sa.Numeric(8,2),nullable=True))
        batch.add_column(sa.Column("ingredients",sa.Text(),nullable=True))
        batch.add_column(sa.Column("attributes_source",sa.String(300),nullable=True))
        batch.add_column(sa.Column("attributes_verified",sa.Boolean(),nullable=False,server_default=sa.false()))
        batch.create_check_constraint("ck_product_category","category IS NULL OR category IN ('water','coffee','tea','soft_drink','energy_drink','snack','other')")
        batch.create_check_constraint("ck_product_sugar","sugar_g IS NULL OR sugar_g >= 0")
        batch.create_check_constraint("ck_product_caffeine","caffeine_mg IS NULL OR caffeine_mg >= 0")

    with op.batch_alter_table("purchase_orders") as batch:
        batch.add_column(sa.Column("product_facts_hash",sa.String(64),nullable=True))

def downgrade():
    with op.batch_alter_table("purchase_orders") as batch:batch.drop_column("product_facts_hash")
    with op.batch_alter_table("products") as batch:
        for name in ("ck_product_category","ck_product_sugar","ck_product_caffeine"):batch.drop_constraint(name,type_="check")
        for name in ("attributes_verified","attributes_source","ingredients","caffeine_mg","sugar_g","volume_ml","category"):batch.drop_column(name)
