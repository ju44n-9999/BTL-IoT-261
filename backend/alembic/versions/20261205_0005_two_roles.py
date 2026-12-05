"""Restrict roles and reset configured demo account credentials once."""
from alembic import op
import sqlalchemy as sa
from app.core.config import get_settings
from app.core.security import hash_password
revision="20261205_0005"
down_revision="20261205_0004"
branch_labels=None
depends_on=None

def upgrade():
    connection=op.get_bind()
    # Keep referenced audit/history rows; retire former staff accounts without granting admin.
    connection.execute(sa.text("UPDATE users SET role='CUSTOMER', is_active=false WHERE role NOT IN ('ADMIN','CUSTOMER')"))
    with op.batch_alter_table("users") as batch:
        batch.drop_constraint("ck_users_role",type_="check")
        batch.create_check_constraint("ck_users_role","role IN ('ADMIN','CUSTOMER')")
    settings=get_settings()
    for name,password,role in ((settings.admin_username,settings.admin_password,"ADMIN"),(settings.customer_username,settings.customer_password,"CUSTOMER")):
        connection.execute(sa.text("UPDATE users SET password_hash=:password, role=:role, is_active=true WHERE username=:name"),{"name":name,"password":hash_password(password),"role":role})
    connection.execute(sa.text("UPDATE refresh_tokens SET revoked_at=CURRENT_TIMESTAMP WHERE revoked_at IS NULL"))

def downgrade():
    raise RuntimeError("Role retirement and password reset cannot be automatically reversed")
