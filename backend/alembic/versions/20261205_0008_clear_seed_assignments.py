"""Clear untouched slot assignments belonging to retired demo products."""
from alembic import op
import sqlalchemy as sa
revision = "20261205_0008"
down_revision = "20261205_0007"
branch_labels = None
depends_on = None

def upgrade():
    db=op.get_bind()
    # Sensor traffic alone does not verify a manually maintained stock quantity.
    # Preserve every slot with a manual adjustment, checkout or dispense record.
    db.execute(sa.text("""UPDATE slots SET product_id=NULL, current_stock=0
        WHERE capacity=8 AND ((slot_code='A01' AND current_stock=6) OR (slot_code='A02' AND current_stock=0) OR (slot_code='A03' AND current_stock=1))
        AND machine_id IN (SELECT id FROM machines WHERE machine_code='VENDO_01')
        AND product_id IN (SELECT id FROM products WHERE is_active=false AND attributes_source IS NULL AND category IS NULL AND
          ((sku='WATER' AND name='Water' AND description='500 ml water' AND price=10)
          OR (sku='COFFEE' AND name='Coffee' AND description='Instant coffee' AND price=15)
          OR (sku='SNACK' AND name='Snack' AND description='Packaged snack' AND price=12)))
        AND NOT EXISTS (SELECT 1 FROM dispense_transactions d WHERE d.slot_id=slots.id)
        AND NOT EXISTS (SELECT 1 FROM purchase_orders o WHERE o.slot_id=slots.id)
        AND NOT EXISTS (SELECT 1 FROM audit_logs a WHERE a.entity_type='slot'
          AND replace(a.entity_id,'-','')=replace(CAST(slots.id AS TEXT),'-','')
          AND a.action IN ('SLOT_UPDATED','SLOT_RESTOCKED'))"""))

def downgrade():
    pass
