"""Add explicit schedule and procurement inputs."""
from alembic import op
import sqlalchemy as sa

revision = "0006_schedule_procurement"
down_revision = "0005_conversation_turns"
branch_labels = None
depends_on = None

def upgrade():
    op.create_table("schedule_tasks", sa.Column("id", sa.String(64), primary_key=True), sa.Column("project_id", sa.String(64), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False), sa.Column("room_id", sa.String(64)), sa.Column("name", sa.String(200), nullable=False), sa.Column("duration_days", sa.Float(), nullable=False), sa.Column("width_change_days_per_m", sa.Float()), sa.Column("status", sa.String(20), nullable=False))
    op.create_table("procurement_items", sa.Column("id", sa.String(64), primary_key=True), sa.Column("project_id", sa.String(64), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False), sa.Column("room_id", sa.String(64)), sa.Column("description", sa.String(200), nullable=False), sa.Column("unit", sa.String(16), nullable=False), sa.Column("quantity_per_m2", sa.Float(), nullable=False), sa.Column("unit_rate", sa.Float()), sa.Column("lead_time_days", sa.Integer()))

def downgrade():
    op.drop_table("procurement_items")
    op.drop_table("schedule_tasks")
