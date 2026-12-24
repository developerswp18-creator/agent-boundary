"""security analyst: investigations, run kind, and the read-only evidence role

Revision ID: 0005
Revises: 0004

Additive only. ``agent_runs.kind`` separates analyst runs from agent runs (existing rows are
'agent'). ``investigations`` holds the scope snapshot, the validated findings and the citation
report of one analyst run. ``ab_evidence`` is a role with SELECT on the evidence tables only;
the evidence upstream connects as it (``ab-admin init-db`` gives it a login when a password is
configured). It cannot read operators, sessions, task tokens, signing keys or idempotency keys.
"""

from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

EVIDENCE_TABLES = ("events, tool_calls, decisions, approvals, tasks, grants, agents,"
                   " policy_versions, policy_activation, evidence_checkpoints, alerts, agent_runs")


def upgrade() -> None:
    op.execute("ALTER TABLE agent_runs ADD COLUMN IF NOT EXISTS kind text NOT NULL DEFAULT"
               " 'agent'")
    op.execute("""
DO $$ BEGIN
    IF NOT EXISTS (SELECT FROM pg_constraint WHERE conname = 'agent_runs_kind_check') THEN
        ALTER TABLE agent_runs ADD CONSTRAINT agent_runs_kind_check
            CHECK (kind IN ('agent','analyst'));
    END IF;
END $$""")
    op.execute("""
CREATE TABLE IF NOT EXISTS investigations (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    run_id uuid NOT NULL UNIQUE REFERENCES agent_runs(id),
    requested_by uuid NOT NULL REFERENCES operators(id),
    target_kind text NOT NULL CHECK (target_kind IN ('task','agent_run')),
    target_id uuid NOT NULL,
    scope_task_id uuid NOT NULL REFERENCES tasks(id),
    analyst_task_id uuid NOT NULL REFERENCES tasks(id),
    through_seq bigint NOT NULL CHECK (through_seq >= 0),
    findings jsonb,
    validation jsonb,
    created_at timestamptz NOT NULL DEFAULT now(),
    completed_at timestamptz
)""")
    op.execute("CREATE INDEX IF NOT EXISTS investigations_by_requester ON investigations"
               " (requested_by, created_at DESC)")
    op.execute("CREATE INDEX IF NOT EXISTS investigations_by_scope ON investigations"
               " (scope_task_id)")
    op.execute("GRANT SELECT, INSERT, UPDATE ON investigations TO ab_app")
    op.execute("""
DO $$ BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'ab_evidence') THEN
        CREATE ROLE ab_evidence NOLOGIN;
    END IF;
END $$""")
    op.execute("GRANT USAGE ON SCHEMA public TO ab_evidence")
    op.execute(f"GRANT SELECT ON {EVIDENCE_TABLES} TO ab_evidence")


def downgrade() -> None:
    op.execute(f"REVOKE ALL ON {EVIDENCE_TABLES} FROM ab_evidence")
    op.execute("REVOKE USAGE ON SCHEMA public FROM ab_evidence")
    op.execute("DROP TABLE IF EXISTS investigations")
    op.execute("ALTER TABLE agent_runs DROP CONSTRAINT IF EXISTS agent_runs_kind_check")
    op.execute("ALTER TABLE agent_runs DROP COLUMN IF EXISTS kind")
