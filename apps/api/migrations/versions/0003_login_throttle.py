"""login throttle: bounded failed sign-in attempts shared by every API worker

Revision ID: 0003
Revises: 0002
"""

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
CREATE TABLE IF NOT EXISTS login_throttle (
    key text PRIMARY KEY CHECK (key ~ '^(user|addr):[0-9a-f]{32}$'),
    attempts integer NOT NULL CHECK (attempts >= 0),
    window_started timestamptz NOT NULL,
    locked_until timestamptz
)""")
    op.execute("CREATE INDEX IF NOT EXISTS login_throttle_window ON login_throttle"
               " (window_started)")
    # Not evidence: rows are counters that expire, so the application role may delete them.
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON login_throttle TO ab_app")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS login_throttle")
