"""fix_request 테이블 생성 (명세 6장)

Revision ID: 0001
Revises:
"""

import sqlalchemy as sa
from alembic import op
from pgvector.sqlalchemy import Vector

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.create_table(
        "fix_request",
        sa.Column("id", sa.Integer, primary_key=True),
        sa.Column("requester", sa.String(100), nullable=False),
        sa.Column("requester_id", sa.String(64), nullable=False),
        sa.Column("channel_id", sa.String(64), nullable=False),
        sa.Column("raw_text", sa.Text, nullable=False),
        sa.Column("status", sa.String(32), nullable=False),
        sa.Column("summary", sa.Text, nullable=False, server_default=""),
        sa.Column("part", sa.String(16), nullable=False, server_default=""),
        sa.Column("assignee", sa.String(100), nullable=False, server_default=""),
        sa.Column("description", sa.Text, nullable=False, server_default=""),
        sa.Column("risk_high", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("embedding", Vector(384), nullable=True),
        sa.Column("matched_key", sa.String(32), nullable=False, server_default=""),
        sa.Column("jira_key", sa.String(32), nullable=False, server_default=""),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now()),
    )
    op.create_index("ix_fix_request_jira_key", "fix_request", ["jira_key"])


def downgrade() -> None:
    op.drop_table("fix_request")
