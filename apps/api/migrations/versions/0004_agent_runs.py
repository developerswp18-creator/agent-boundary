"""agent runs: persistent state of model-driven runs under an existing task

Revision ID: 0004
Revises: 0003
"""

from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

STATES = ("'queued','awaiting_model','awaiting_tool','awaiting_approval','completed','denied',"
          "'cancelled','expired','failed','outcome_unknown'")
LIVE = "'queued','awaiting_model','awaiting_tool','awaiting_approval'"


def upgrade() -> None:
    op.execute(f"""
CREATE TABLE IF NOT EXISTS agent_runs (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    task_id uuid NOT NULL REFERENCES tasks(id),
    agent_id uuid NOT NULL REFERENCES agents(id),
    created_by uuid NOT NULL REFERENCES operators(id),
    idempotency_key text NOT NULL CHECK (length(idempotency_key) BETWEEN 8 AND 128),
    request_hash text NOT NULL,
    objective text NOT NULL CHECK (length(objective) BETWEEN 1 AND 2000),
    state text NOT NULL CHECK (state IN ({STATES})),
    code text,
    provider text NOT NULL,
    model text NOT NULL,
    max_model_requests integer NOT NULL CHECK (max_model_requests > 0),
    max_tool_calls integer NOT NULL CHECK (max_tool_calls > 0),
    model_requests integer NOT NULL DEFAULT 0 CHECK (model_requests >= 0),
    tool_calls integer NOT NULL DEFAULT 0 CHECK (tool_calls >= 0),
    prompt_tokens bigint,
    completion_tokens bigint,
    cancel_requested boolean NOT NULL DEFAULT false,
    approval_id uuid REFERENCES approvals(id),
    final_answer text CHECK (length(final_answer) <= 8000),
    token_id uuid REFERENCES task_tokens(id),
    lease_owner text,
    lease_expires_at timestamptz,
    recoveries integer NOT NULL DEFAULT 0,
    deadline_at timestamptz NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    finished_at timestamptz,
    UNIQUE (created_by, idempotency_key)
)""")
    # At most one live run per task: two runs would share one budget and confuse the history.
    op.execute(f"CREATE UNIQUE INDEX IF NOT EXISTS agent_runs_one_live_per_task ON agent_runs"
               f" (task_id) WHERE state IN ({LIVE})")
    op.execute(f"CREATE INDEX IF NOT EXISTS agent_runs_runnable ON agent_runs (state,"
               f" lease_expires_at) WHERE state IN ({LIVE})")
    op.execute("CREATE INDEX IF NOT EXISTS agent_runs_created ON agent_runs (created_at)")
    op.execute("""
CREATE TABLE IF NOT EXISTS agent_run_steps (
    run_id uuid NOT NULL REFERENCES agent_runs(id),
    seq integer NOT NULL CHECK (seq > 0),
    kind text NOT NULL CHECK (kind IN ('objective','model','tool','approval','final','error')),
    status text NOT NULL,
    payload jsonb NOT NULL,
    message jsonb,
    call_id uuid,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (run_id, seq)
)""")
    op.execute("GRANT SELECT, INSERT, UPDATE ON agent_runs, agent_run_steps TO ab_app")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS agent_run_steps")
    op.execute("DROP TABLE IF EXISTS agent_runs")
