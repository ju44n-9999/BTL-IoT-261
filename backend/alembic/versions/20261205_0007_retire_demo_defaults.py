"""Retire unchanged demo defaults without deleting historical records."""
from alembic import op
import sqlalchemy as sa
revision = "20261205_0007"
down_revision = "20261205_0006"
branch_labels = None
depends_on = None

def upgrade():
    db = op.get_bind()
    db.execute(sa.text("UPDATE machines SET name='VendoAI 01' WHERE machine_code='VENDO_01' AND name='Lab vending machine'"))
    db.execute(sa.text("UPDATE machines SET location_label='' WHERE machine_code='VENDO_01' AND location_label='Lab 101'"))
    db.execute(sa.text("UPDATE machines SET status='OFFLINE', firmware_version=NULL WHERE last_seen_at IS NULL AND machine_code='VENDO_01' AND firmware_version='1.0.0'"))
    db.execute(sa.text("UPDATE devices SET firmware_version=NULL WHERE last_seen_at IS NULL AND firmware_version='1.0.0'"))
    # Do not infer that edited products or stock with operational history are fake.
    for sku, name, description, price in [("WATER","Water","500 ml water",10),("COFFEE","Coffee","Instant coffee",15),("SNACK","Snack","Packaged snack",12)]:
        params=dict(sku=sku,name=name,description=description,price=price)
        rows=db.execute(sa.text("SELECT id FROM products WHERE sku=:sku AND name=:name AND description=:description AND price=:price AND category IS NULL AND sugar_g IS NULL AND caffeine_mg IS NULL AND attributes_source IS NULL AND attributes_verified=false"),params).all()
        for (product_id,) in rows:
            # Active/past orders remain fully intact; retire only never-used seed entries.
            used=db.execute(sa.text("SELECT count(*) FROM purchase_orders WHERE product_id=:id"),dict(id=product_id)).scalar()
            if used:
                continue
            db.execute(sa.text("UPDATE products SET is_active=false WHERE id=:id"),dict(id=product_id))
            db.execute(sa.text("UPDATE slots SET product_id=NULL, current_stock=0 WHERE product_id=:id AND machine_id IN (SELECT id FROM machines WHERE machine_code='VENDO_01') AND NOT EXISTS (SELECT 1 FROM dispense_transactions d WHERE d.slot_id=slots.id) AND NOT EXISTS (SELECT 1 FROM telemetry t WHERE t.machine_id=slots.machine_id)"),dict(id=product_id))

def downgrade():
    # Measured/user-entered values must never be replaced with demo values.
    pass
