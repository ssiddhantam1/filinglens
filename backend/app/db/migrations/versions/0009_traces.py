"""traces of every Question run, with each step's input and output

Revision ID: 0009
Revises: 0008
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0009"
down_revision = "0008"


def upgrade() -> None:
    op.create_table(
        "traces",
        sa.Column("id", sa.String(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False),
        sa.Column("answer_id", sa.Uuid(), sa.ForeignKey("messages.id", ondelete="CASCADE")),
        sa.Column(
            "conversation_id", sa.Uuid(), sa.ForeignKey("conversations.id", ondelete="CASCADE")
        ),
        sa.Column("question", sa.String(), nullable=False),
        sa.Column("error", sa.String()),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.func.clock_timestamp(),
            nullable=False,
        ),
    )
    for column in ("user_id", "answer_id", "conversation_id", "created_at"):
        op.create_index(f"ix_traces_{column}", "traces", [column])
    op.add_column("trace_steps", sa.Column("trace_id", sa.String()))
    op.add_column("trace_steps", sa.Column("input", JSONB()))
    op.add_column("trace_steps", sa.Column("output", JSONB()))
    # Steps saved before kept no trace id, so each of those traces takes its Answer's.
    op.execute(
        "INSERT INTO traces (id, user_id, answer_id, conversation_id, question, created_at) "
        "SELECT replace(a.id::text, '-', ''), a.user_id, a.id, a.conversation_id, q.content, "
        "a.created_at FROM messages a JOIN messages q ON q.id = a.question_id "
        "WHERE a.id IN (SELECT message_id FROM trace_steps)"
    )
    op.execute("UPDATE trace_steps SET trace_id = replace(message_id::text, '-', '')")
    op.alter_column("trace_steps", "trace_id", nullable=False)
    op.drop_column("trace_steps", "message_id")  # and with it its unique constraint
    op.drop_column("trace_steps", "user_id")  # a step belongs to whoever its trace does
    op.create_foreign_key(
        "trace_steps_trace_id_fkey",
        "trace_steps",
        "traces",
        ["trace_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_unique_constraint(
        "trace_steps_trace_id_position_key", "trace_steps", ["trace_id", "position"]
    )


def downgrade() -> None:
    # Traces are working records, which the earlier shape cannot all hold.
    op.execute("DELETE FROM trace_steps")
    op.drop_column("trace_steps", "trace_id")
    op.drop_column("trace_steps", "input")
    op.drop_column("trace_steps", "output")
    op.add_column(
        "trace_steps", sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id"), nullable=False)
    )
    op.add_column(
        "trace_steps",
        sa.Column(
            "message_id",
            sa.Uuid(),
            sa.ForeignKey("messages.id", ondelete="CASCADE"),
            nullable=False,
        ),
    )
    op.create_index("ix_trace_steps_user_id", "trace_steps", ["user_id"])
    op.create_unique_constraint(
        "trace_steps_message_id_position_key", "trace_steps", ["message_id", "position"]
    )
    op.drop_table("traces")
