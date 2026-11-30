"""Persist generated room furnishings."""
from alembic import op
import sqlalchemy as sa

revision = "0010_room_furnishings"
down_revision = "0009_walls_and_roofs"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("rooms", sa.Column("furniture", sa.JSON(), nullable=False, server_default="[]"))


def downgrade():
    op.drop_column("rooms", "furniture")
