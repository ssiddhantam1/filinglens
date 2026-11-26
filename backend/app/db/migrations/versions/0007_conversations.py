"""conversations

Revision ID: 0007
Revises: 0006
"""

import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"


def upgrade() -> None:
    op.create_table(
        "conversations",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("title", sa.String(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.clock_timestamp(),
            nullable=False,
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.clock_timestamp(),
            nullable=False,
        ),
    )
    op.create_index("ix_conversations_user_id", "conversations", ["user_id"])
    op.add_column("messages", sa.Column("conversation_id", sa.Uuid(), nullable=True))
    # Each earlier Question becomes a Conversation of its own, sharing its id.
    op.execute(
        "INSERT INTO conversations (id, user_id, title, created_at, updated_at) "
        "SELECT id, user_id, CASE WHEN length(content) <= 80 THEN content "
        "ELSE left(content, 79) || '…' END, created_at, created_at "
        "FROM messages WHERE role = 'question'"
    )
    op.execute("UPDATE messages SET conversation_id = COALESCE(question_id, id)")
    op.alter_column("messages", "conversation_id", nullable=False)
    op.create_foreign_key(
        "messages_conversation_id_fkey",
        "messages",
        "conversations",
        ["conversation_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_index("ix_messages_conversation_id", "messages", ["conversation_id"])


def downgrade() -> None:
    op.drop_column("messages", "conversation_id")
    op.drop_table("conversations")
