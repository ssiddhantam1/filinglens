"""users table with the default user"""

import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None

DEFAULT_USER_ID = "00000000-0000-0000-0000-000000000001"


def upgrade() -> None:
    op.create_table(
        "users",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.execute(f"INSERT INTO users (id) VALUES ('{DEFAULT_USER_ID}')")


def downgrade() -> None:
    op.drop_table("users")
