"""Add explicit-rate BOQ items."""
from alembic import op
import sqlalchemy as sa

revision = "0002_boq_items"
down_revision = "0001_initial"
branch_labels = None
depends_on = None

def upgrade():
    op.create_table("boq_items", sa.Column("id", sa.String(64), primary_key=True), sa.Column("project_id", sa.String(64), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False), sa.Column("room_id", sa.String(64), sa.ForeignKey("rooms.id", ondelete="CASCADE"), nullable=False), sa.Column("description", sa.String(200), nullable=False), sa.Column("unit", sa.String(8), nullable=False), sa.Column("unit_rate", sa.Float(), nullable=False))

def downgrade():
    op.drop_table("boq_items")
