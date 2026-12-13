"""Persist server-generated booking cards alongside Sally messages."""
from alembic import op
import sqlalchemy as sa

revision = "0007_sally_attachments"
down_revision = "0006_ingestion_records"
branch_labels = None
depends_on = None

def upgrade():
    op.add_column("ai_messages", sa.Column("attachment", sa.Text(), nullable=True))

def downgrade():
    op.drop_column("ai_messages", "attachment")
