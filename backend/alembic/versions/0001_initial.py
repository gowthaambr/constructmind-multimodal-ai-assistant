"""Initial project and canonical building model schema."""
from alembic import op
import sqlalchemy as sa

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None

def upgrade():
    op.create_table("projects", sa.Column("id", sa.String(64), primary_key=True), sa.Column("name", sa.String(200), nullable=False), sa.Column("location", sa.String(200)), sa.Column("currency", sa.String(3), nullable=False), sa.Column("budget", sa.Float()), sa.Column("units", sa.String(16), nullable=False), sa.Column("created_at", sa.DateTime(timezone=True), nullable=False), sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False))
    op.create_table("building_models", sa.Column("id", sa.String(64), primary_key=True), sa.Column("project_id", sa.String(64), sa.ForeignKey("projects.id", ondelete="CASCADE"), unique=True, nullable=False), sa.Column("version", sa.Integer(), nullable=False), sa.Column("schema_version", sa.String(16), nullable=False), sa.Column("units", sa.String(16), nullable=False), sa.Column("metadata", sa.JSON(), nullable=False))
    op.create_table("levels", sa.Column("id", sa.String(64), primary_key=True), sa.Column("building_model_id", sa.String(64), sa.ForeignKey("building_models.id", ondelete="CASCADE"), nullable=False), sa.Column("name", sa.String(120), nullable=False), sa.Column("elevation_m", sa.Float(), nullable=False), sa.Column("height_m", sa.Float(), nullable=False), sa.Column("order", sa.Integer(), nullable=False))
    op.create_table("rooms", sa.Column("id", sa.String(64), primary_key=True), sa.Column("level_id", sa.String(64), sa.ForeignKey("levels.id", ondelete="CASCADE"), nullable=False), sa.Column("name", sa.String(120), nullable=False), sa.Column("length_m", sa.Float(), nullable=False), sa.Column("width_m", sa.Float(), nullable=False))

def downgrade():
    op.drop_table("rooms")
    op.drop_table("levels")
    op.drop_table("building_models")
    op.drop_table("projects")
