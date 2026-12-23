"""Tool bridge (AG-08): MCP tool listings to model tool definitions, and validation of the
model's tool requests before anything reaches the gateway."""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest
from agent_boundary.agent import tools as t

READ_SCHEMA = {"$schema": "https://json-schema.org/draft/2020-12/schema", "type": "object",
               "properties": {"path": {"type": "string", "maxLength": 200}},
               "required": ["path"], "additionalProperties": False}


def listed():
    return [
        SimpleNamespace(name="filesystem__read_file", description="Read a file.",
                        input_schema=READ_SCHEMA),
        {"name": "postgres__select_rows", "description": "Select.",
         "inputSchema": {"type": "object", "properties": {}}},
        SimpleNamespace(name="bad name!", description="", input_schema={"type": "object"}),
        SimpleNamespace(name="not_object", description="", input_schema={"type": "array"}),
        SimpleNamespace(name="x" * 65, description="", input_schema={"type": "object"}),
    ]


def test_from_mcp_keeps_only_model_compatible_tools():
    tools = t.from_mcp(listed())
    assert [x.name for x in tools] == ["filesystem__read_file", "postgres__select_rows"]
    defs = t.to_model(tools)
    assert defs[0] == {"type": "function", "function": {
        "name": "filesystem__read_file", "description": "Read a file.",
        "parameters": {k: v for k, v in READ_SCHEMA.items() if k != "$schema"}}}


def test_descriptions_are_bounded():
    long = SimpleNamespace(name="a", description="d" * 5000, input_schema={"type": "object"})
    assert len(t.from_mcp([long])[0].description) == t.MAX_DESCRIPTION_CHARS


@pytest.mark.parametrize("name,raw,code", [
    ("shell__exec", "{}", "unknown_tool"),
    ("filesystem__read_file", "{not json", "arguments_not_json"),
    ("filesystem__read_file", "[1]", "arguments_not_object"),
    ("filesystem__read_file", "{}", "arguments_invalid"),
    ("filesystem__read_file", json.dumps({"path": "/a", "extra": 1}), "arguments_invalid"),
    ("filesystem__read_file", json.dumps({"path": "a" * 300}), "arguments_invalid"),
    ("filesystem__read_file", json.dumps({"path": "a" * 20000}), "arguments_too_large"),
])
def test_invalid_requests_are_rejected_with_a_code(name, raw, code):
    with pytest.raises(t.ArgumentError) as e:
        t.validate_call(t.from_mcp(listed()), name, raw)
    assert e.value.code == code


def test_valid_request_returns_parsed_arguments():
    assert t.validate_call(t.from_mcp(listed()), "filesystem__read_file",
                           '{"path": "/public/README.txt"}') == {"path": "/public/README.txt"}
    assert t.validate_call(t.from_mcp(listed()), "postgres__select_rows", "") == {}


def test_tool_results_are_redacted_and_bounded():
    out = t.result_for_model("token abt_" + "Z" * 43 + " " + "y" * 100, 60)
    assert "abt_ZZZ" not in out and "[truncated:" in out
    assert t.result_for_model("short", 60) == "short"
