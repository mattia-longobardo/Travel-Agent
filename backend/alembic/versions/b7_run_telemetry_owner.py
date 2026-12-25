"""run telemetry: owner_id, the chat owner at run time, so analytics attribute the runs of a
deleted chat to its owner (not to who ran them on a shared chat)

Revision ID: b7_run_telemetry_owner
Revises: b6_run_telemetry_keep
Create Date: 2026-12-25 12:00:00
"""
import sqlalchemy as sa
from alembic import op

revision = "b7_run_telemetry_owner"
down_revision = "b6_run_telemetry_keep"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("run_telemetry", sa.Column("owner_id", sa.Integer(), nullable=True))
    op.create_foreign_key("run_telemetry_owner_id_fkey", "run_telemetry", "users",
                          ["owner_id"], ["id"])
    op.create_index("ix_run_telemetry_owner_id", "run_telemetry", ["owner_id"])
    # Rows of deleted chats stay NULL: analytics fall back to user_id for them.
    op.execute("UPDATE run_telemetry SET owner_id = "
               "(SELECT owner_id FROM chats WHERE chats.id = run_telemetry.chat_id) "
               "WHERE owner_id IS NULL")


def downgrade() -> None:
    op.drop_index("ix_run_telemetry_owner_id", table_name="run_telemetry")
    op.drop_constraint("run_telemetry_owner_id_fkey", "run_telemetry", type_="foreignkey")
    op.drop_column("run_telemetry", "owner_id")
