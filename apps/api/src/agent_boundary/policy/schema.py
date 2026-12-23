"""Structural JSON Schema (draft-07) for policy documents, derived from ``policy.document``.

``policy.document.validate_document`` is the authority. This schema exists so editors (Monaco)
can offer completion and early structural feedback. It is built from the validator's own
constants, and ``tests/unit/test_policy_schema.py`` keeps the two in step:

* every document the validator accepts is accepted by the schema (the schema is never stricter);
* structural mistakes the validator rejects are also rejected by the schema;
* the condition vocabulary equals the names ``validate_condition`` handles.

Rules the schema cannot express, and that only the server checks (``SEMANTIC_ONLY``), are listed
so tools can show them instead of implying the schema is complete.
"""

from __future__ import annotations

from typing import Any

from agent_boundary.policy import document as d

DIALECT = "http://json-schema.org/draft-07/schema#"
SCHEMA_ID = "urn:agent-boundary:policy-document:v1"


def _pattern(rx: Any) -> str:
    """The validator applies ``fullmatch``; anchor the ECMA pattern the same way."""
    p: str = rx.pattern
    p = p[1:] if p.startswith("^") else p
    p = p[:-1] if p.endswith("$") else p
    return f"^{p}$"


IDENT = {"type": "string", "pattern": _pattern(d.IDENT_RE)}
LABEL = {"type": "string", "pattern": _pattern(d.LABEL_RE)}
# Canonical-path rules (NFC, no dot segments, no control characters...) are semantic; the
# structural part is "a string that starts with /".
PREFIX = {"type": "string", "minLength": 1, "pattern": "^/"}
SCALAR = {"type": ["string", "integer", "boolean"]}

# Conditions whose body shape is known. Keys are the names validate_condition accepts.
_BODY: dict[str, dict[str, Any]] = {
    "path_under": {"type": "object", "additionalProperties": False, "required": ["arg", "prefixes"],
                   "properties": {"arg": IDENT,
                                  "prefixes": {"type": "array", "minItems": 1, "items": PREFIX}}},
    "arg_eq": {"type": "object", "additionalProperties": False, "required": ["arg", "value"],
               "properties": {"arg": IDENT, "value": SCALAR}},
    "arg_in": {"type": "object", "additionalProperties": False, "required": ["arg", "values"],
               "properties": {"arg": IDENT,
                              "values": {"type": "array", "minItems": 1, "items": SCALAR}}},
    "arg_le": {"type": "object", "additionalProperties": False, "required": ["arg", "value"],
               "properties": {"arg": IDENT, "value": {"type": "integer"}}},
    "table_in": {"type": "object", "additionalProperties": False, "required": ["tables"],
                 "properties": {"tables": {"type": "array", "minItems": 1, "items": IDENT}}},
    "columns_subset": {"type": "object", "additionalProperties": False, "required": ["allowed"],
                       "properties": {"allowed": {"type": "array", "items": IDENT}}},
    "label_in": {"type": "object", "additionalProperties": False, "required": ["labels"],
                 "properties": {"labels": {"type": "array", "minItems": 1, "items": LABEL}}},
    "result_label_in": {"type": "object", "additionalProperties": False, "required": ["labels"],
                        "properties": {"labels": {"type": "array", "minItems": 1,
                                                  "items": LABEL}}},
    "task_calls_le": {"type": "object", "additionalProperties": False, "required": ["value"],
                      "properties": {"value": {"type": "integer", "minimum": 0}}},
    "result_bytes_le": {"type": "object", "additionalProperties": False, "required": ["value"],
                        "properties": {"value": {"type": "integer", "minimum": 0}}},
}
COMBINATORS = ("all", "any", "not")
CONDITION_NAMES = frozenset(_BODY) | frozenset(COMBINATORS)

SEMANTIC_ONLY: tuple[str, ...] = (
    f"Condition nesting deeper than {d.MAX_DEPTH} levels is rejected.",
    f"Documents larger than {d.MAX_BYTES} bytes (serialized) are rejected.",
    "Rule ids must be unique within a document.",
    "Path prefixes must be canonical: NFC, no compatibility characters, no backslash, no"
    " control characters, no empty, '.' or '..' segments, segments up to 255 characters,"
    " at most 1024 characters.",
    "Integers must be JSON integers; the schema dialect also accepts values such as 1.0.",
    "Tool names and argument names are checked against the active registry and grants at"
    " evaluation time, not by the document validator.",
)


def _condition(phase: str) -> dict[str, Any]:
    ref = f"#/definitions/{phase}Condition"
    names = sorted(n for n in _BODY if phase == "post" or n not in d.POST_ONLY)
    alternatives: list[dict[str, Any]] = [
        {"type": "object", "additionalProperties": False, "required": [n],
         "properties": {n: _BODY[n]}} for n in names]
    alternatives += [
        {"type": "object", "additionalProperties": False, "required": [n],
         "properties": {n: {"type": "array", "items": {"$ref": ref}}}} for n in ("all", "any")]
    alternatives.append({"type": "object", "additionalProperties": False, "required": ["not"],
                         "properties": {"not": {"$ref": ref}}})
    return {"type": "object", "minProperties": 1, "maxProperties": 1,
            "propertyNames": {"enum": [*names, "all", "any", "not"]}, "oneOf": alternatives}


def policy_schema() -> dict[str, Any]:
    """Return a new copy of the schema document."""
    rule_common = {
        "id": {"type": "string", "pattern": _pattern(d.RULE_ID_RE)},
        "effect": {"enum": list(d.EFFECTS)},
        "description": {"type": "string", "maxLength": 200},
        "tools": {"type": "array", "minItems": 1,
                  "items": {"anyOf": [{"const": "*"},
                                      {"type": "string", "pattern": _pattern(d.TOOL_RE)}]}},
        "phase": {"enum": list(d.PHASES)},
        "when": {"type": "object"},
    }
    rule = {
        "type": "object", "additionalProperties": False, "required": ["id", "effect", "tools"],
        "properties": rule_common,
        "if": {"required": ["phase"], "properties": {"phase": {"const": "post"}}},
        "then": {"properties": {"effect": {"const": "deny"},
                                "when": {"$ref": "#/definitions/postCondition"}}},
        "else": {"properties": {"when": {"$ref": "#/definitions/preCondition"}}},
    }
    return {
        "$schema": DIALECT,
        "$id": SCHEMA_ID,
        "title": "Agent Boundary policy document (schema 1)",
        "description": "Structural schema derived from the server validator. The server's"
                       " validation result is authoritative.",
        "type": "object",
        "additionalProperties": False,
        "required": ["schema", "name", "rules"],
        "properties": {
            "schema": {"const": d.SCHEMA_VERSION},
            "name": {"type": "string", "minLength": 1, "maxLength": 64},
            "catalog": {
                "type": "object", "additionalProperties": False,
                "properties": {
                    "tables": {
                        "type": "object", "propertyNames": IDENT,
                        "additionalProperties": {
                            "type": "object", "additionalProperties": False,
                            "required": ["columns"],
                            "properties": {"columns": {
                                "type": "object", "minProperties": 1, "propertyNames": IDENT,
                                "additionalProperties": {"type": "array", "items": LABEL}}}}},
                    "paths": {"type": "array", "items": {
                        "type": "object", "additionalProperties": False,
                        "required": ["prefix", "labels"],
                        "properties": {"prefix": PREFIX,
                                       "labels": {"type": "array", "items": LABEL}}}},
                    "redact_labels": {"type": "array", "items": LABEL},
                },
            },
            "limits": {
                "type": "object", "additionalProperties": False,
                "properties": {k: {"type": "integer", "minimum": 1}
                               for k in sorted(d.DEFAULT_LIMITS)},
            },
            "rules": {"type": "array", "maxItems": d.MAX_RULES,
                      "items": {"$ref": "#/definitions/rule"}},
        },
        "definitions": {
            "rule": rule,
            "preCondition": _condition("pre"),
            "postCondition": _condition("post"),
        },
        "x-agent-boundary": {
            "schema_version": d.SCHEMA_VERSION,
            "authoritative_validation": "POST /v1/policies/{pid}/validate",
            "semantic_only": list(SEMANTIC_ONLY),
        },
    }
