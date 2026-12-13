"""Persist the current conversation-scoped itinerary."""
from alembic import op
import sqlalchemy as sa
revision = "0008_sally_itinerary"
down_revision = "0007_sally_attachments"
branch_labels = None
depends_on = None

def upgrade():
    op.add_column("ai_conversations",sa.Column("itinerary",sa.Text(),nullable=True))

def downgrade():
    op.drop_column("ai_conversations","itinerary")
