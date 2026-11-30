"""Persist room walls and roofs in the canonical model."""
from alembic import op
import sqlalchemy as sa

revision = "0009_walls_and_roofs"
down_revision = "0008_impact_reports"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("rooms", sa.Column("walls", sa.JSON(), nullable=False, server_default="[]"))
    op.add_column("rooms", sa.Column("roof", sa.JSON(), nullable=True))


def downgrade():
    op.drop_column("rooms", "roof")
    op.drop_column("rooms", "walls")
