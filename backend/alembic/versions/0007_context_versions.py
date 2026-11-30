"""Track non-geometric project inputs used by change previews."""
from alembic import op
import sqlalchemy as sa
from sqlalchemy import inspect

revision = "0007_context_versions"
down_revision = "0006_schedule_procurement"
branch_labels = None
depends_on = None

def upgrade():
    inspector = inspect(op.get_bind())
    project_columns = {column["name"] for column in inspector.get_columns("projects")}
    change_columns = {column["name"] for column in inspector.get_columns("change_records")}
    if "context_version" not in project_columns:
        op.add_column("projects", sa.Column("context_version", sa.Integer(), nullable=False, server_default="1"))
    if "context_version_before" not in change_columns:
        op.add_column("change_records", sa.Column("context_version_before", sa.Integer(), nullable=False, server_default="1"))
    if "context_version_after" not in change_columns:
        op.add_column("change_records", sa.Column("context_version_after", sa.Integer()))

def downgrade():
    op.drop_column("change_records", "context_version_after")
    op.drop_column("change_records", "context_version_before")
    op.drop_column("projects", "context_version")
