"""baseline schema: operators, tasks, grants, policy, calls, approvals, ledger

Revision ID: 0001
Revises:
"""

from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

TABLES = """
CREATE TABLE operators (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    username text NOT NULL UNIQUE CHECK (username ~ '^[a-z0-9_.-]{3,64}$'),
    password_hash text NOT NULL,
    roles text[] NOT NULL,
    disabled boolean NOT NULL DEFAULT false,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE operator_sessions (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    operator_id uuid NOT NULL REFERENCES operators(id),
    token_hash bytea NOT NULL UNIQUE,
    expires_at timestamptz NOT NULL,
    revoked_at timestamptz,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE agents (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    name text NOT NULL UNIQUE CHECK (name ~ '^[a-z0-9_.-]{1,64}$'),
    disabled boolean NOT NULL DEFAULT false,
    created_by uuid REFERENCES operators(id),
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE upstreams (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    name text NOT NULL UNIQUE CHECK (name ~ '^[a-z0-9]{1,32}$'),
    command text NOT NULL,
    args jsonb NOT NULL DEFAULT '[]',
    env_names jsonb NOT NULL DEFAULT '[]',
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE tool_registry (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    upstream_id uuid NOT NULL REFERENCES upstreams(id),
    tool_name text NOT NULL,
    qualified_name text NOT NULL UNIQUE,
    pinned_schema jsonb,
    schema_hash text,
    observed_schema_hash text NOT NULL,
    observed_schema jsonb NOT NULL,
    observed_description text,
    pinned_description text,
    status text NOT NULL CHECK (status IN ('unpinned','active','quarantined')),
    discovered_at timestamptz NOT NULL DEFAULT now(),
    pinned_at timestamptz,
    pinned_by uuid REFERENCES operators(id),
    UNIQUE (upstream_id, tool_name)
);
CREATE TABLE policy_versions (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    policy_key text NOT NULL,
    version integer NOT NULL,
    document jsonb NOT NULL,
    ir jsonb,
    ir_hash text,
    status text NOT NULL CHECK (status IN ('draft','published','active','archived')),
    created_by uuid REFERENCES operators(id),
    published_by uuid REFERENCES operators(id),
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (policy_key, version)
);
CREATE TABLE policy_activation (
    singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
    policy_version_id uuid REFERENCES policy_versions(id),
    activated_by uuid REFERENCES operators(id),
    activated_at timestamptz
);
INSERT INTO policy_activation (singleton) VALUES (true);
CREATE TABLE policy_tests (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    policy_version_id uuid NOT NULL REFERENCES policy_versions(id),
    name text NOT NULL,
    input jsonb NOT NULL,
    expected_outcome text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (policy_version_id, name)
);
CREATE TABLE grants (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    grant_doc jsonb NOT NULL,
    grant_hash text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE tasks (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    agent_id uuid NOT NULL REFERENCES agents(id),
    objective text NOT NULL CHECK (length(objective) <= 2000),
    state text NOT NULL CHECK (state IN ('active','completed','expired','revoked','exhausted')),
    grant_id uuid NOT NULL REFERENCES grants(id),
    budget integer NOT NULL CHECK (budget > 0),
    calls_used integer NOT NULL DEFAULT 0,
    created_by uuid NOT NULL REFERENCES operators(id),
    created_at timestamptz NOT NULL DEFAULT now(),
    expires_at timestamptz NOT NULL,
    ended_at timestamptz,
    revoke_reason text,
    CHECK (calls_used >= 0 AND calls_used <= budget)
);
CREATE INDEX tasks_state ON tasks (state, expires_at);
CREATE TABLE task_tokens (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    task_id uuid NOT NULL REFERENCES tasks(id),
    token_hash bytea NOT NULL UNIQUE,
    expires_at timestamptz NOT NULL,
    revoked_at timestamptz,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE tool_calls (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    task_id uuid NOT NULL REFERENCES tasks(id),
    seq integer NOT NULL,
    tool text NOT NULL,
    args_normalized jsonb,
    args_hash text,
    state text NOT NULL CHECK (state IN ('received','denied','held','executing','succeeded',
        'failed','timed_out','cancelled','delivered','withheld')),
    error_code text,
    result_hash text,
    result_bytes integer,
    trace_id text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    started_at timestamptz,
    finished_at timestamptz,
    duration_us bigint,
    UNIQUE (task_id, seq)
);
CREATE INDEX tool_calls_state ON tool_calls (state);
CREATE TABLE decisions (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    tool_call_id uuid NOT NULL REFERENCES tool_calls(id),
    phase text NOT NULL CHECK (phase IN ('pre','post')),
    outcome text NOT NULL,
    reasons jsonb NOT NULL,
    input jsonb NOT NULL,
    policy_version_id uuid REFERENCES policy_versions(id),
    ir_hash text,
    evaluator_version text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (tool_call_id, phase)
);
CREATE TABLE approvals (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    origin_call_id uuid NOT NULL REFERENCES tool_calls(id),
    consumed_by_call_id uuid REFERENCES tool_calls(id),
    task_id uuid NOT NULL REFERENCES tasks(id),
    task_created_by uuid NOT NULL REFERENCES operators(id),
    tool text NOT NULL,
    args_normalized jsonb NOT NULL,
    binding_hash text NOT NULL,
    rule_ids jsonb NOT NULL,
    state text NOT NULL CHECK (state IN ('pending','approved','rejected','expired','cancelled',
        'consumed')),
    requested_at timestamptz NOT NULL DEFAULT now(),
    expires_at timestamptz NOT NULL,
    decided_by uuid REFERENCES operators(id),
    decided_at timestamptz,
    note text,
    consumed_at timestamptz
);
CREATE UNIQUE INDEX approvals_live_binding ON approvals (binding_hash)
    WHERE state IN ('pending','approved');
CREATE INDEX approvals_state ON approvals (state, expires_at);
CREATE TABLE ledger_state (
    singleton boolean PRIMARY KEY DEFAULT true CHECK (singleton),
    ledger_id uuid NOT NULL,
    last_seq bigint NOT NULL DEFAULT 0,
    last_hash bytea NOT NULL
);
INSERT INTO ledger_state (singleton, ledger_id, last_hash)
SELECT true, lid, sha256(convert_to('agent-boundary/ledger/v1/' || lid::text, 'UTF8'))
FROM (SELECT gen_random_uuid() AS lid) AS t;
CREATE TABLE events (
    seq bigint PRIMARY KEY,
    id uuid NOT NULL UNIQUE,
    type text NOT NULL,
    task_id uuid,
    call_id uuid,
    envelope jsonb NOT NULL,
    prev_hash bytea NOT NULL,
    event_hash bytea NOT NULL UNIQUE,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX events_task ON events (task_id, seq);
CREATE INDEX events_call ON events (call_id, seq);
CREATE INDEX events_type ON events (type, seq);
CREATE TABLE evidence_checkpoints (
    seq_through bigint PRIMARY KEY,
    ledger_id uuid NOT NULL,
    head_hash bytea NOT NULL,
    key_id text NOT NULL,
    body jsonb NOT NULL,
    signature text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE signing_keys (
    key_id text PRIMARY KEY,
    public_key text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    retired_at timestamptz
);
CREATE TABLE alerts (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    rule text NOT NULL,
    severity text NOT NULL CHECK (severity IN ('info','warning','critical')),
    message text NOT NULL,
    dedupe_key text NOT NULL UNIQUE,
    first_event_seq bigint,
    state text NOT NULL DEFAULT 'open' CHECK (state IN ('open','acknowledged')),
    created_at timestamptz NOT NULL DEFAULT now(),
    acked_by uuid REFERENCES operators(id),
    acked_at timestamptz
);
CREATE TABLE idempotency_keys (
    operator_id uuid NOT NULL REFERENCES operators(id),
    key text NOT NULL,
    request_hash text NOT NULL,
    response jsonb NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (operator_id, key)
);
"""

PROTECT = """
CREATE FUNCTION ab_forbid_mutation() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION '% on % is not permitted: evidence tables are append-only',
        TG_OP, TG_TABLE_NAME USING ERRCODE = 'insufficient_privilege';
END $$;
CREATE TRIGGER events_append_only BEFORE UPDATE OR DELETE ON events
    FOR EACH ROW EXECUTE FUNCTION ab_forbid_mutation();
CREATE TRIGGER events_no_truncate BEFORE TRUNCATE ON events
    FOR EACH STATEMENT EXECUTE FUNCTION ab_forbid_mutation();
CREATE TRIGGER checkpoints_append_only BEFORE UPDATE OR DELETE ON evidence_checkpoints
    FOR EACH ROW EXECUTE FUNCTION ab_forbid_mutation();
CREATE TRIGGER decisions_append_only BEFORE UPDATE OR DELETE ON decisions
    FOR EACH ROW EXECUTE FUNCTION ab_forbid_mutation();
CREATE TRIGGER grants_immutable BEFORE UPDATE OR DELETE ON grants
    FOR EACH ROW EXECUTE FUNCTION ab_forbid_mutation();
"""

ROLES = """
DO $$ BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'ab_app') THEN
        CREATE ROLE ab_app NOLOGIN;
    END IF;
END $$;
GRANT USAGE ON SCHEMA public TO ab_app;
GRANT SELECT, INSERT ON ALL TABLES IN SCHEMA public TO ab_app;
GRANT UPDATE ON operators, operator_sessions, agents, upstreams, tool_registry,
    policy_versions, policy_activation, tasks, task_tokens, tool_calls, approvals,
    ledger_state, signing_keys, alerts TO ab_app;
"""


def statements(sql: str) -> list[str]:
    """Split a script into single statements (asyncpg runs one statement per call).

    Statements end with ';' at end of line, outside $$ ... $$ bodies.
    """
    out: list[str] = []
    buf: list[str] = []
    in_dollar = False
    for line in sql.strip().splitlines():
        buf.append(line)
        if line.count("$$") % 2 == 1:
            in_dollar = not in_dollar
        if line.rstrip().endswith(";") and not in_dollar:
            out.append("\n".join(buf))
            buf = []
    if buf and "".join(buf).strip():
        raise RuntimeError("unterminated statement in migration script")
    return out


def upgrade() -> None:
    for block in (TABLES, PROTECT, ROLES):
        for stmt in statements(block):
            op.execute(stmt)


DROP_ORDER = [
    "idempotency_keys", "alerts", "signing_keys", "evidence_checkpoints", "events",
    "ledger_state", "approvals", "decisions", "tool_calls", "task_tokens", "tasks", "grants",
    "policy_tests", "policy_activation", "policy_versions", "tool_registry", "upstreams",
    "agents", "operator_sessions", "operators",
]


def downgrade() -> None:
    """Drop objects created by upgrade. The alembic version table must survive."""
    for table in DROP_ORDER:
        op.execute(f"DROP TABLE IF EXISTS {table} CASCADE")
    op.execute("DROP FUNCTION IF EXISTS ab_forbid_mutation() CASCADE")
