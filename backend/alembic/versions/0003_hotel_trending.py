"""Track genuine engagement and distinguish seeded properties."""
from alembic import op
import sqlalchemy as sa

revision = "0003_hotel_trending"
down_revision = "0002_partner_applications"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("hotels", sa.Column("is_demo", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.execute("UPDATE hotels SET is_demo = 1 WHERE name LIKE '% — Demo' AND description LIKE 'Fictional sample stay in %'")
    op.create_table("hotel_engagements",
        sa.Column("hotel_id", sa.Integer(), sa.ForeignKey("hotels.id"), primary_key=True),
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), primary_key=True),
        sa.Column("kind", sa.String(20), primary_key=True),
        sa.Column("occurred_at", sa.DateTime(), nullable=False))
    op.create_index("ix_hotel_engagements_occurred_at", "hotel_engagements", ["occurred_at"])


def downgrade():
    op.drop_index("ix_hotel_engagements_occurred_at", table_name="hotel_engagements")
    op.drop_table("hotel_engagements")
    op.drop_column("hotels", "is_demo")
