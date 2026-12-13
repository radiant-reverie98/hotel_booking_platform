"""Track successfully indexed source records."""
from alembic import op
import sqlalchemy as sa
revision = "0006_ingestion_records"
down_revision = "0005_ai_memory"
branch_labels = None
depends_on = None

def upgrade():
    op.create_table("ai_ingestion_records",
        sa.Column("collection", sa.String(100), primary_key=True),
        sa.Column("source_id", sa.Integer(), primary_key=True),
        sa.Column("fingerprint", sa.String(64), nullable=False),
        sa.Column("updated_at", sa.DateTime(), server_default=sa.func.now(), nullable=False))

def downgrade():
    op.drop_table("ai_ingestion_records")
