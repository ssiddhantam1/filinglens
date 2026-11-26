"""answer checks

Revision ID: 0005
Revises: 0004
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0005"
down_revision = "0004"


def upgrade() -> None:
    op.add_column("messages", sa.Column("checks", postgresql.JSONB(), nullable=True))


def downgrade() -> None:
    op.drop_column("messages", "checks")
