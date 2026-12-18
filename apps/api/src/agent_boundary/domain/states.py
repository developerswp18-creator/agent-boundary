"""Explicit state machines as data (core-slice design section 4).

Each machine is a transition table. ``transition`` is the only way services
change state, so illegal transitions raise and are covered by property tests.
"""

from __future__ import annotations

from collections.abc import Mapping
from enum import StrEnum
from typing import TypeVar

S = TypeVar("S", bound=StrEnum)


class IllegalTransitionError(Exception):
    def __init__(self, machine: str, src: str, dst: str) -> None:
        super().__init__(f"{machine}: illegal transition {src} -> {dst}")
        self.machine, self.src, self.dst = machine, src, dst


class TaskState(StrEnum):
    ACTIVE = "active"
    COMPLETED = "completed"
    EXPIRED = "expired"
    REVOKED = "revoked"
    EXHAUSTED = "exhausted"


class CallState(StrEnum):
    RECEIVED = "received"
    DENIED = "denied"
    HELD = "held"
    EXECUTING = "executing"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    TIMED_OUT = "timed_out"
    CANCELLED = "cancelled"
    DELIVERED = "delivered"
    WITHHELD = "withheld"


class ApprovalState(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    EXPIRED = "expired"
    CANCELLED = "cancelled"
    CONSUMED = "consumed"


class PolicyState(StrEnum):
    DRAFT = "draft"
    PUBLISHED = "published"
    ACTIVE = "active"
    ARCHIVED = "archived"


TASK_TRANSITIONS: Mapping[TaskState, frozenset[TaskState]] = {
    TaskState.ACTIVE: frozenset(
        {TaskState.COMPLETED, TaskState.EXPIRED, TaskState.REVOKED, TaskState.EXHAUSTED}
    ),
    TaskState.COMPLETED: frozenset(),
    TaskState.EXPIRED: frozenset(),
    TaskState.REVOKED: frozenset(),
    TaskState.EXHAUSTED: frozenset(),
}

CALL_TRANSITIONS: Mapping[CallState, frozenset[CallState]] = {
    CallState.RECEIVED: frozenset({CallState.DENIED, CallState.HELD, CallState.EXECUTING}),
    CallState.DENIED: frozenset(),
    CallState.HELD: frozenset(),
    CallState.EXECUTING: frozenset(
        {CallState.SUCCEEDED, CallState.FAILED, CallState.TIMED_OUT, CallState.CANCELLED}
    ),
    CallState.SUCCEEDED: frozenset({CallState.DELIVERED, CallState.WITHHELD}),
    CallState.FAILED: frozenset(),
    CallState.TIMED_OUT: frozenset(),
    CallState.CANCELLED: frozenset(),
    CallState.DELIVERED: frozenset(),
    CallState.WITHHELD: frozenset(),
}

APPROVAL_TRANSITIONS: Mapping[ApprovalState, frozenset[ApprovalState]] = {
    ApprovalState.PENDING: frozenset(
        {
            ApprovalState.APPROVED,
            ApprovalState.REJECTED,
            ApprovalState.EXPIRED,
            ApprovalState.CANCELLED,
        }
    ),
    ApprovalState.APPROVED: frozenset(
        {ApprovalState.CONSUMED, ApprovalState.EXPIRED, ApprovalState.CANCELLED}
    ),
    ApprovalState.REJECTED: frozenset(),
    ApprovalState.EXPIRED: frozenset(),
    ApprovalState.CANCELLED: frozenset(),
    ApprovalState.CONSUMED: frozenset(),
}

POLICY_TRANSITIONS: Mapping[PolicyState, frozenset[PolicyState]] = {
    PolicyState.DRAFT: frozenset({PolicyState.PUBLISHED}),
    PolicyState.PUBLISHED: frozenset({PolicyState.ACTIVE, PolicyState.ARCHIVED}),
    PolicyState.ACTIVE: frozenset({PolicyState.PUBLISHED, PolicyState.ARCHIVED}),
    PolicyState.ARCHIVED: frozenset({PolicyState.PUBLISHED}),
}

def transition(machine: str, table: Mapping[S, frozenset[S]], src: S, dst: S) -> S:
    """Return ``dst`` if the transition is allowed, else raise."""
    if dst not in table.get(src, frozenset()):
        raise IllegalTransitionError(machine, str(src), str(dst))
    return dst


def terminal(table: Mapping[S, frozenset[S]], state: S) -> bool:
    return not table[state]
