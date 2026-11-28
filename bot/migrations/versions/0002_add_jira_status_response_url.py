"""Jira 상태 추적과 토큰 없는 응답용 열 추가 (명세 v0.4, D-11·D-12)

Revision ID: 0002
Revises: 0001
"""

import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "fix_request",
        sa.Column("jira_status", sa.String(32), nullable=False, server_default=""),
    )
    op.add_column(
        "fix_request",
        sa.Column("response_url", sa.Text, nullable=False, server_default=""),
    )


def downgrade() -> None:
    op.drop_column("fix_request", "response_url")
    op.drop_column("fix_request", "jira_status")
