"""caches for embeddings, Answers and (for Eval runs) model replies

Revision ID: 0010
Revises: 0009
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import ARRAY, JSONB

revision = "0010"
down_revision = "0009"


def _created_at() -> sa.Column:
    return sa.Column(
        "created_at",
        sa.DateTime(timezone=True),
        server_default=sa.func.clock_timestamp(),
        nullable=False,
    )


def upgrade() -> None:
    op.create_table(
        "embedding_cache",
        sa.Column("key", sa.String(), primary_key=True),
        sa.Column("model", sa.String(), nullable=False),
        sa.Column("vector", ARRAY(sa.Float()), nullable=False),
        _created_at(),
    )
    op.create_table(
        "answer_cache",
        sa.Column("key", sa.String(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("version", sa.String(), nullable=False),
        sa.Column("answer", JSONB(), nullable=False),
        _created_at(),
    )
    op.create_index("ix_answer_cache_user_id", "answer_cache", ["user_id"])
    op.create_table(
        "model_cache",
        sa.Column("key", sa.String(), primary_key=True),
        sa.Column("reply", sa.String(), nullable=False),
        sa.Column("usage", JSONB(), nullable=False),
        _created_at(),
    )


def downgrade() -> None:
    for table in ("model_cache", "answer_cache", "embedding_cache"):
        op.drop_table(table)
