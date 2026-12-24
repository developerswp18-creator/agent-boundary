from __future__ import annotations

import itertools

import pytest
from agent_boundary.domain import states as s

MACHINES = [
    ("task", s.TASK_TRANSITIONS, s.TaskState),
    ("call", s.CALL_TRANSITIONS, s.CallState),
    ("approval", s.APPROVAL_TRANSITIONS, s.ApprovalState),
    ("policy", s.POLICY_TRANSITIONS, s.PolicyState),
    ("agent_run", s.AGENT_RUN_TRANSITIONS, s.AgentRunState),
]


@pytest.mark.parametrize(("name", "table", "enum"), MACHINES)
def test_only_table_transitions_are_accepted(name, table, enum):
    for src, dst in itertools.product(enum, enum):
        if dst in table[src]:
            assert s.transition(name, table, src, dst) == dst
        else:
            with pytest.raises(s.IllegalTransitionError):
                s.transition(name, table, src, dst)


@pytest.mark.parametrize(("name", "table", "enum"), MACHINES)
def test_table_is_total_over_states(name, table, enum):
    assert set(table) == set(enum)
    for dsts in table.values():
        assert dsts <= set(enum)


def test_terminal_states_are_final():
    for st in (s.TaskState.REVOKED, s.TaskState.EXPIRED, s.TaskState.COMPLETED,
               s.TaskState.EXHAUSTED):
        assert s.terminal(s.TASK_TRANSITIONS, st)
    assert s.terminal(s.CALL_TRANSITIONS, s.CallState.HELD)
    assert s.terminal(s.APPROVAL_TRANSITIONS, s.ApprovalState.CONSUMED)
    assert not s.terminal(s.TASK_TRANSITIONS, s.TaskState.ACTIVE)


def test_agent_run_terminal_states_and_no_replay_after_unknown_outcome():
    ar = s.AgentRunState
    assert s.AGENT_RUN_TERMINAL == {ar.COMPLETED, ar.DENIED, ar.CANCELLED, ar.EXPIRED, ar.FAILED,
                                    ar.OUTCOME_UNKNOWN}
    # A tool call in flight can only end in a known result or outcome_unknown, never a requeue.
    assert ar.QUEUED not in s.AGENT_RUN_TRANSITIONS[ar.AWAITING_TOOL]
    # Only a run waiting for the model (no side effects yet) may be requeued by recovery.
    assert {src for src, dst in s.AGENT_RUN_TRANSITIONS.items() if ar.QUEUED in dst} == {
        ar.AWAITING_MODEL}
