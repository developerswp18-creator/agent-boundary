from __future__ import annotations

import itertools

import pytest
from agent_boundary.domain import states as s

MACHINES = [
    ("task", s.TASK_TRANSITIONS, s.TaskState),
    ("call", s.CALL_TRANSITIONS, s.CallState),
    ("approval", s.APPROVAL_TRANSITIONS, s.ApprovalState),
    ("policy", s.POLICY_TRANSITIONS, s.PolicyState),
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
