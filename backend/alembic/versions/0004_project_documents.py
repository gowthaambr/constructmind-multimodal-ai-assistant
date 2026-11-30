"""Add local project document intake and review records."""
from alembic import op
import sqlalchemy as sa

revision = "0004_project_documents"
down_revision = "0003_change_records"
branch_labels = None
depends_on = None

def upgrade():
    op.create_table("project_documents", sa.Column("id", sa.String(64), primary_key=True), sa.Column("project_id", sa.String(64), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False), sa.Column("original_name", sa.String(255), nullable=False), sa.Column("content_type", sa.String(120), nullable=False), sa.Column("storage_key", sa.String(512), nullable=False), sa.Column("status", sa.String(24), nullable=False), sa.Column("extraction_json", sa.JSON(), nullable=False), sa.Column("reviewed_json", sa.JSON()), sa.Column("reviewed_at", sa.DateTime(timezone=True)), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False))

def downgrade():
    op.drop_table("project_documents")
