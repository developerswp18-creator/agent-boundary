"""Tool schemas for the model, and validation of what the model asks for.

The model sees only tools the gateway listed for the run's task (grant intersected with active,
pinned registry entries), with the operator-pinned description and schema. Everything the model
returns is untrusted: a tool call is forwarded to the gateway only if it names a listed tool and
its arguments parse to a JSON object that satisfies the pinned schema. The gateway validates
again and decides; this check only avoids wasting budget on calls that cannot succeed.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

import jsonschema

from agent_boundary.observability.redaction import redact

MAX_ARGUMENT_BYTES = 16 * 1024
MAX_DESCRIPTION_CHARS = 1024
NAME_OK = frozenset("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_-")


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    schema: dict[str, Any]


def from_mcp(tools: list[Any]) -> list[Tool]:
    """Convert MCP ``tools/list`` entries. Tools whose name or schema the model API cannot take
    are left out (they remain callable by other clients through the gateway)."""
    out: list[Tool] = []
    for t in tools:
        name = getattr(t, "name", None) if not isinstance(t, dict) else t.get("name")
        desc = getattr(t, "description", None) if not isinstance(t, dict) else t.get("description")
        if isinstance(t, dict):
            schema = t.get("inputSchema", t.get("input_schema"))
        else:  # the MCP SDK has used both spellings
            schema = getattr(t, "input_schema", None) or getattr(t, "inputSchema", None)
        if not (isinstance(name, str) and 0 < len(name) <= 64 and set(name) <= NAME_OK):
            continue
        if not (isinstance(schema, dict) and schema.get("type") == "object"):
            continue
        out.append(Tool(name, (desc or "")[:MAX_DESCRIPTION_CHARS], schema))
    return out


def to_model(tools: list[Tool]) -> list[dict[str, Any]]:
    """Chat-completions function tool definitions."""
    defs = []
    for t in tools:
        params = {k: v for k, v in t.schema.items() if k not in ("$schema", "$id")}
        defs.append({"type": "function",
                     "function": {"name": t.name, "description": t.description,
                                  "parameters": params}})
    return defs


class ArgumentError(Exception):
    def __init__(self, code: str, where: str = "") -> None:
        super().__init__(code)
        self.code, self.where = code, where


def validate_call(tools: list[Tool], name: str, raw_arguments: str) -> dict[str, Any]:
    """Return the parsed arguments, or raise ArgumentError with a safe code."""
    tool = next((t for t in tools if t.name == name), None)
    if tool is None:
        raise ArgumentError("unknown_tool")
    if len(raw_arguments.encode("utf-8", "replace")) > MAX_ARGUMENT_BYTES:
        raise ArgumentError("arguments_too_large")
    try:
        args = json.loads(raw_arguments or "{}")
    except ValueError:
        raise ArgumentError("arguments_not_json") from None
    if not isinstance(args, dict):
        raise ArgumentError("arguments_not_object")
    err = next(iter(jsonschema.Draft202012Validator(tool.schema).iter_errors(args)), None)
    if err is not None:
        raise ArgumentError("arguments_invalid",
                            "/".join(str(p) for p in err.absolute_path)[:100])
    return args


def result_for_model(text: str, limit: int) -> str:
    """Tool output as the model sees it: secret shapes masked, length bounded."""
    out = redact(text)
    if len(out) > limit:
        out = out[:limit] + f"\n[truncated: {len(text) - limit} more characters]"
    return out
