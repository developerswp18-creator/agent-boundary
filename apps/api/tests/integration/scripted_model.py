"""TEST FIXTURE ONLY: a scripted stand-in for a language model.

It replaces the provider adapter in integration tests so the real runner, the real ``/mcp``
gateway, the real policy and the real upstreams can be exercised without any external model
call. Each step of a script decides the next "model reply" from the conversation the runner
sent, the same input a real model receives. It is never used by production code; live-model
behaviour is verified separately (docs/engineering/agent-runtime.md, section "Live model").
"""

from __future__ import annotations

import copy
import inspect
import itertools
import json
from collections.abc import Awaitable, Callable
from typing import Any

from agent_boundary.agent.provider import ModelReply, ToolCallRequest

MODEL = "scripted-test-model"
Step = Callable[["Request"], "ModelReply | Awaitable[ModelReply]"]
_ids = itertools.count(1)


class Request:
    """What the runner sent for one model request."""

    def __init__(self, messages: list[dict[str, Any]], tools: list[dict[str, Any]] | None,
                 final_only: bool) -> None:
        self.messages, self.tools, self.final_only = messages, tools, final_only

    @property
    def tool_names(self) -> list[str]:
        return [t["function"]["name"] for t in self.tools or []]

    def tool_results(self) -> list[str]:
        return [m["content"] for m in self.messages if m.get("role") == "tool"]

    def last_tool_result(self) -> str:
        results = self.tool_results()
        return results[-1] if results else ""


def reply(content: str | None = None, calls: list[tuple[str, Any]] | None = None) -> ModelReply:
    tcs = tuple(ToolCallRequest(f"call_{next(_ids)}", name,
                                args if isinstance(args, str) else json.dumps(args))
                for name, args in calls or [])
    return ModelReply(content=content, tool_calls=tcs,
                      finish_reason="tool_calls" if tcs else "stop", prompt_tokens=11,
                      completion_tokens=7, attempts=1, duration_ms=1, model=MODEL)


def call(name: str, args: Any) -> Step:
    return lambda _req: reply(None, [(name, args)])


def answer(text: str | Callable[[Request], str]) -> Step:
    return lambda req: reply(text(req) if callable(text) else text)


class ScriptedModel:
    """Plays ``steps`` in order; after the last step it answers ``"script finished"``."""

    def __init__(self, *steps: Step) -> None:
        self.steps = list(steps)
        self.requests: list[Request] = []

    def factory(self, _settings: Any) -> ScriptedModel:
        return self

    async def complete(self, messages: list[dict[str, Any]],
                       tools: list[dict[str, Any]] | None, *,
                       final_only: bool = False) -> ModelReply:
        req = Request(copy.deepcopy(messages), copy.deepcopy(tools), final_only)
        self.requests.append(req)
        if len(self.requests) > len(self.steps):
            return reply("script finished")
        out = self.steps[len(self.requests) - 1](req)
        return await out if inspect.isawaitable(out) else out
