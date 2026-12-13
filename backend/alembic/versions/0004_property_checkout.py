"""Partner opt-in and confirmed pay-at-property reservations."""
from alembic import op
import sqlalchemy as sa

revision = "0004_property_checkout"
down_revision = "0003_hotel_trending"
branch_labels = None
depends_on = None

def upgrade():
    op.add_column("hotels", sa.Column("pay_at_property", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.execute("UPDATE hotels SET pay_at_property = 1 WHERE is_demo = 1")
    for name, size in (("payment_method",32), ("guest_name",150), ("guest_email",254), ("guest_phone",32), ("request_id",36)):
        op.add_column("bookings", sa.Column(name, sa.String(size), nullable=True))
    op.create_unique_constraint("uq_bookings_request_id","bookings",["request_id"])

def downgrade():
    op.drop_constraint("uq_bookings_request_id","bookings",type_="unique")
    for name in ("payment_method","guest_name","guest_email","guest_phone","request_id"):
        op.drop_column("bookings",name)
    op.drop_column("hotels","pay_at_property")
