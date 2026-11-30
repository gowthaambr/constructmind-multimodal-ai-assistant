"""Add preview, apply, history, and undo records."""
from alembic import op
import sqlalchemy as sa

revision = "0003_change_records"
down_revision = "0002_boq_items"
branch_labels = None
depends_on = None

def upgrade():
    op.create_table("change_records", sa.Column("id", sa.String(64), primary_key=True), sa.Column("project_id", sa.String(64), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False), sa.Column("parent_change_id", sa.String(64), sa.ForeignKey("change_records.id", ondelete="SET NULL")), sa.Column("action", sa.String(16), nullable=False), sa.Column("status", sa.String(16), nullable=False), sa.Column("room_id", sa.String(64), nullable=False), sa.Column("before_json", sa.JSON(), nullable=False), sa.Column("after_json", sa.JSON(), nullable=False), sa.Column("area_delta_m2", sa.Float(), nullable=False), sa.Column("cost_delta", sa.Float()), sa.Column("model_version_before", sa.Integer(), nullable=False), sa.Column("model_version_after", sa.Integer()), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False))

def downgrade():
    op.drop_table("change_records")
