"""Structural security tests (GR-10, GW-10)."""

from __future__ import annotations

import pathlib
import re

SRC = pathlib.Path(__file__).resolve().parents[2] / "src" / "agent_boundary"
LLM_CLIENTS = re.compile(
    r"^\s*(?:from|import)\s+(openai|anthropic|boto3|langchain\w*|litellm|google\.generativeai"
    r"|cohere|mistralai|transformers)\b", re.MULTILINE)


def test_policy_and_domain_packages_import_no_llm_client():
    for pkg in ("policy", "domain", "evidence", "services", "gateway", "api"):
        for p in (SRC / pkg).rglob("*.py"):
            assert not LLM_CLIENTS.search(p.read_text()), f"LLM client import in {p}"


def test_policy_core_has_no_io_imports():
    forbidden = re.compile(
        r"^\s*(?:from|import)\s+(socket|requests|httpx|sqlalchemy|asyncpg|subprocess|os|time|"
        r"datetime|random|secrets|asyncio)\b", re.MULTILINE)
    for name in ("evaluator.py", "guards.py", "document.py", "analyzer.py", "compiler.py"):
        text = (SRC / "policy" / name).read_text()
        assert not forbidden.search(text), f"I/O or nondeterminism import in policy/{name}"
