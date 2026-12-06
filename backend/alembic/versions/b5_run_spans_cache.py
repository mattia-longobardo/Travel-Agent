"""run telemetry: node/MCP/LLM spans, cached prompt tokens, search cache hits and misses

Revision ID: b5_run_spans_cache
Revises: b4_run_model_usage
Create Date: 2026-12-06 15:00:00
"""
from alembic import op
import sqlalchemy as sa

revision = "b5_run_spans_cache"
down_revision = "b4_run_model_usage"
branch_labels = None
depends_on = None

_COUNTS = ("cached_tokens", "search_cache_hits", "search_cache_misses")


def upgrade() -> None:
    for name in _COUNTS:
        op.add_column("run_telemetry",
                      sa.Column(name, sa.Integer(), nullable=False, server_default="0"))
    op.add_column("run_telemetry", sa.Column("spans", sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column("run_telemetry", "spans")
    for name in reversed(_COUNTS):
        op.drop_column("run_telemetry", name)
