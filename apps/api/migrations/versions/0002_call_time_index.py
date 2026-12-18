"""index tool_calls by creation time for bounded dashboard range queries

Revision ID: 0002
Revises: 0001
"""

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("CREATE INDEX IF NOT EXISTS tool_calls_created_at ON tool_calls (created_at)")


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS tool_calls_created_at")
