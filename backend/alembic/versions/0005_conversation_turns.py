"""Add project-scoped typed conversation history."""
from alembic import op
import sqlalchemy as sa

revision = "0005_conversation_turns"
down_revision = "0004_project_documents"
branch_labels = None
depends_on = None

def upgrade():
    op.create_table("conversation_turns", sa.Column("id", sa.String(64), primary_key=True), sa.Column("project_id", sa.String(64), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False), sa.Column("request_text", sa.String(2000), nullable=False), sa.Column("assistant_text", sa.String(2000), nullable=False), sa.Column("interpretation_json", sa.JSON(), nullable=False), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False))

def downgrade():
    op.drop_table("conversation_turns")
