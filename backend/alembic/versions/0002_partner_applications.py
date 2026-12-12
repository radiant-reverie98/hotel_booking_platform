"""Persist partner onboarding drafts and verification readiness."""
from alembic import op
import sqlalchemy as sa

revision = "0002_partner_applications"
down_revision = "0001_initial"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table("partner_applications",
        sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id"), primary_key=True),
        sa.Column("payload", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now(), nullable=False))


def downgrade():
    op.drop_table("partner_applications")
