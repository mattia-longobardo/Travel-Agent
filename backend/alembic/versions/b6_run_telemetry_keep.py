"""run telemetry: drop the FKs to chats and messages, so the analytics rows outlive a deleted
chat (deleted by the 365-day retention instead)

Revision ID: b6_run_telemetry_keep
Revises: b5_run_spans_cache
Create Date: 2026-12-25 03:00:00
"""
from alembic import op

revision = "b6_run_telemetry_keep"
down_revision = "b5_run_spans_cache"
branch_labels = None
depends_on = None

# Postgres default names of the b3 constraints.
_FKS = (("run_telemetry_chat_id_fkey", "chat_id", "chats"),
        ("run_telemetry_message_id_fkey", "message_id", "messages"))


def upgrade() -> None:
    for name, _column, _table in _FKS:
        op.drop_constraint(name, "run_telemetry", type_="foreignkey")


def downgrade() -> None:
    # Rows of deleted chats would break the FKs: they go before the constraints come back.
    op.execute("DELETE FROM run_telemetry WHERE chat_id NOT IN (SELECT id FROM chats)")
    op.execute("UPDATE run_telemetry SET message_id = NULL "
               "WHERE message_id IS NOT NULL AND message_id NOT IN (SELECT id FROM messages)")
    for name, column, table in _FKS:
        op.create_foreign_key(name, "run_telemetry", table, [column], ["id"])
