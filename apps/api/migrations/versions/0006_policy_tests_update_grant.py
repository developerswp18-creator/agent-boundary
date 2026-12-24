"""policy tests: let the application role update a saved case in place

Revision ID: 0006
Revises: 0005

``services/policies.add_test`` saves a case with ``INSERT ... ON CONFLICT (policy_version_id,
name) DO UPDATE SET input, expected_outcome``. PostgreSQL checks UPDATE privilege on the SET
columns for every such statement, even when it inserts, and the baseline gave ``ab_app`` only
SELECT and INSERT on ``policy_tests``. Saving any case therefore failed under the application
role (tests ran as the owner, so they did not see it).

Column privileges only: ``id``, ``policy_version_id``, ``name`` and ``created_at`` stay
read-only for ``ab_app``. Downgrade revokes exactly these two column privileges and leaves every
other privilege as it was.
"""

from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("GRANT UPDATE (input, expected_outcome) ON policy_tests TO ab_app")


def downgrade() -> None:
    op.execute("REVOKE UPDATE (input, expected_outcome) ON policy_tests FROM ab_app")
