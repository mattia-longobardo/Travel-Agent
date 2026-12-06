"""run telemetry: per-model token usage and write-time cost

Revision ID: b4_run_model_usage
Revises: b3_run_telemetry
Create Date: 2026-12-06 03:00:00
"""
from alembic import op
import sqlalchemy as sa

revision = "b4_run_model_usage"
down_revision = "b3_run_telemetry"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("run_telemetry", sa.Column("usage_by_model", sa.JSON(), nullable=True))
    op.add_column("run_telemetry", sa.Column("cost_usd", sa.Float(), nullable=True))


def downgrade() -> None:
    op.drop_column("run_telemetry", "cost_usd")
    op.drop_column("run_telemetry", "usage_by_model")
