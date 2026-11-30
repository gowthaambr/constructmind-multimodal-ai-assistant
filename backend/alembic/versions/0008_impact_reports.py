"""Add saved verification and impact reports."""
from alembic import op
import sqlalchemy as sa

revision = "0008_impact_reports"
down_revision = "0007_context_versions"
branch_labels = None
depends_on = None

def upgrade():
    op.create_table("impact_reports", sa.Column("id", sa.String(64), primary_key=True), sa.Column("project_id", sa.String(64), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False), sa.Column("model_version", sa.Integer()), sa.Column("context_version", sa.Integer(), nullable=False), sa.Column("report_json", sa.JSON(), nullable=False), sa.Column("generated_at", sa.DateTime(timezone=True), nullable=False))

def downgrade():
    op.drop_table("impact_reports")
