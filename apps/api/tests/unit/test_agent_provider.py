"""Provider adapter (AG-10): request shape, retries, error codes, bounds. No network is used:
every response comes from an httpx.MockTransport defined here."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest
from agent_boundary.agent import provider as p
from agent_boundary.config import Settings
from pydantic import SecretStr

KEY = "gsk_" + "k" * 48  # key-shaped test value, not a real key


def settings(**kw) -> Settings:
    base = {"database_url": "postgresql+asyncpg://u:p@localhost/db",
            "signing_key_file": Path("/nonexistent/signing.key"), "agent_enabled": True,
            "agent_provider": "groq", "agent_base_url": "https://api.groq.com/openai/v1",
            "agent_model": "openai/gpt-oss-120b", "agent_api_key": SecretStr(KEY),
            "agent_max_retries": 2, "agent_max_backoff_s": 5.0}
    return Settings(**{**base, **kw})


def ok_body(**msg) -> dict:
    return {"model": "openai/gpt-oss-120b", "choices": [{
        "finish_reason": "tool_calls" if msg.get("tool_calls") else "stop",
        "message": {"role": "assistant", "content": None, **msg}}],
        "usage": {"prompt_tokens": 12, "completion_tokens": 3}}


class Recorder:
    def __init__(self, *responses) -> None:
        self.responses = list(responses)
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        r = self.responses.pop(0)
        if isinstance(r, Exception):
            raise r
        return httpx.Response(r.status_code, headers=r.headers, content=r.content)  # fresh


def provider(rec: Recorder, **kw):
    sleeps: list[float] = []

    async def sleep(d: float) -> None:
        sleeps.append(d)

    return p.Provider(settings(**kw), transport=httpx.MockTransport(rec), sleep=sleep), sleeps


MSGS = [{"role": "system", "content": "s"}, {"role": "user", "content": "u"}]
TOOLS = [{"type": "function", "function": {"name": "filesystem__read_file", "description": "d",
                                           "parameters": {"type": "object"}}}]


def test_status_requires_explicit_enablement_and_a_key():
    assert not p.status(settings(agent_enabled=False)).configured
    assert "https" in p.status(settings(agent_base_url="http://example.com/v1")).reason
    assert p.status(settings(agent_base_url="http://127.0.0.1:8080/v1")).configured
    assert "API key" in p.status(settings(agent_api_key=None)).reason
    st = p.status(settings())
    assert st.configured and st.endpoint_host == "api.groq.com"
    assert KEY not in repr(st)
    with pytest.raises(p.ProviderError) as e:
        p.Provider(settings(agent_enabled=False))
    assert e.value.code == "provider_not_configured"


def test_key_file_is_read_and_stripped(tmp_path):
    f = tmp_path / "agent.key"
    f.write_text(KEY + "\n")
    s = settings(agent_api_key=None, agent_api_key_file=f)
    assert p.status(s).configured and p._api_key(s) == KEY
    f.write_text("")
    assert not p.status(s).configured


def test_groq_request_shape():
    body = p.build_request(settings(), MSGS, TOOLS)
    assert body["model"] == "openai/gpt-oss-120b" and body["stream"] is False
    assert body["tools"] == TOOLS and body["tool_choice"] == "auto"
    assert body["parallel_tool_calls"] is False and body["include_reasoning"] is False
    assert body["reasoning_effort"] == "low" and body["max_completion_tokens"] == 1024
    assert "reasoning_format" not in body  # mutually exclusive with include_reasoning
    final = p.build_request(settings(), MSGS, TOOLS, final_only=True)
    assert final["tool_choice"] == "none" and final["tools"] == TOOLS
    generic = p.build_request(settings(agent_provider="openai-compatible"), MSGS, None)
    assert "include_reasoning" not in generic and "reasoning_effort" not in generic
    assert "tools" not in generic and "tool_choice" not in generic


async def test_successful_tool_call_reply():
    rec = Recorder(httpx.Response(200, json=ok_body(tool_calls=[{
        "id": "c1", "type": "function",
        "function": {"name": "filesystem__read_file", "arguments": '{"path":"/public/a"}'}}])))
    prov, _ = provider(rec)
    reply = await prov.complete(MSGS, TOOLS)
    assert reply.tool_calls[0].name == "filesystem__read_file"
    assert reply.tool_calls[0].arguments == '{"path":"/public/a"}'
    assert reply.prompt_tokens == 12 and reply.completion_tokens == 3 and reply.attempts == 1
    req = rec.requests[0]
    assert str(req.url) == "https://api.groq.com/openai/v1/chat/completions"
    assert req.headers["authorization"] == f"Bearer {KEY}"
    assert json.loads(req.content)["messages"] == MSGS


async def test_reasoning_in_a_reply_is_ignored():
    rec = Recorder(httpx.Response(200, json=ok_body(content="answer", reasoning="private")))
    prov, _ = provider(rec)
    reply = await prov.complete(MSGS, None)
    assert reply.content == "answer" and "private" not in repr(reply)


async def test_rate_limit_honours_retry_after_then_succeeds():
    rec = Recorder(httpx.Response(429, headers={"retry-after": "2"}, json={"error": {}}),
                   httpx.Response(200, json=ok_body(content="fine")))
    prov, sleeps = provider(rec)
    reply = await prov.complete(MSGS, None)
    assert reply.content == "fine" and reply.attempts == 2 and sleeps[0] >= 2.0


async def test_retry_after_ms_is_used():
    rec = Recorder(httpx.Response(429, headers={"retry-after-ms": "1500"}),
                   httpx.Response(200, json=ok_body(content="fine")))
    prov, sleeps = provider(rec)
    await prov.complete(MSGS, None)
    assert 1.5 <= sleeps[0] < 2.0


async def test_long_rate_limit_gives_up_without_waiting():
    rec = Recorder(httpx.Response(429, headers={"retry-after": "600"}))
    prov, sleeps = provider(rec)
    with pytest.raises(p.ProviderError) as e:
        await prov.complete(MSGS, None)
    assert e.value.code == "rate_limited" and e.value.attempts == 1 and sleeps == []


@pytest.mark.parametrize("status,code", [
    (401, "provider_auth_failed"), (403, "provider_auth_failed"),
    (404, "model_or_endpoint_not_found"), (413, "request_too_large"),
    (422, "request_rejected")])
async def test_client_errors_are_not_retried(status, code):
    rec = Recorder(httpx.Response(status, json={"error": {"message": f"bad key {KEY}"}}))
    prov, _ = provider(rec)
    with pytest.raises(p.ProviderError) as e:
        await prov.complete(MSGS, None)
    assert e.value.code == code and e.value.status == status and len(rec.requests) == 1
    assert KEY not in str(e.value) and KEY not in repr(e.value.__dict__)


async def test_decommissioned_model_and_invalid_tool_call():
    rec = Recorder(httpx.Response(400, json={"error": {"code": "model_decommissioned"}}))
    prov, _ = provider(rec)
    with pytest.raises(p.ProviderError) as e:
        await prov.complete(MSGS, None)
    assert e.value.code == "model_or_endpoint_not_found"
    rec = Recorder(*[httpx.Response(400, json={"error": {"code": "tool_use_failed"}})] * 3)
    prov, _ = provider(rec)
    with pytest.raises(p.ProviderError) as e:
        await prov.complete(MSGS, TOOLS)
    assert e.value.code == "invalid_tool_call_generated" and e.value.attempts == 3


@pytest.mark.parametrize("failure", [
    httpx.Response(500), httpx.Response(503), httpx.Response(200, content=b"not json"),
    httpx.Response(200, json={"choices": []}), httpx.Response(200, json=ok_body(content="")),
    httpx.ReadTimeout("slow"), httpx.ConnectError("down")])
async def test_transient_failures_retry_then_fail_with_a_code(failure):
    rec = Recorder(failure, failure, failure)
    prov, sleeps = provider(rec)
    with pytest.raises(p.ProviderError) as e:
        await prov.complete(MSGS, None)
    assert e.value.attempts == 3 and len(sleeps) == 2 and len(rec.requests) == 3
    assert e.value.code in ("provider_unavailable", "malformed_response", "empty_response",
                            "provider_timeout", "provider_unreachable")


async def test_transient_failure_then_success():
    rec = Recorder(httpx.Response(502), httpx.Response(200, json=ok_body(content="ok")))
    prov, _ = provider(rec)
    assert (await prov.complete(MSGS, None)).attempts == 2


async def test_oversized_response_is_refused():
    rec = Recorder(httpx.Response(200, content=b"x" * 5000))
    prov, _ = provider(rec, agent_max_response_bytes=1000)
    with pytest.raises(p.ProviderError) as e:
        await prov.complete(MSGS, None)
    assert e.value.code == "response_too_large" and len(rec.requests) == 1


async def test_non_function_tool_calls_are_refused():
    rec = Recorder(httpx.Response(200, json=ok_body(tool_calls=[{
        "id": "c1", "type": "browser_search", "function": {"name": "x", "arguments": "{}"}}])))
    prov, _ = provider(rec)
    with pytest.raises(p.ProviderError) as e:
        await prov.complete(MSGS, TOOLS)
    assert e.value.code == "unsupported_tool_type"


async def test_redirects_are_not_followed():
    rec = Recorder(httpx.Response(307, headers={"location": "https://elsewhere.example/x"}))
    prov, _ = provider(rec)
    with pytest.raises(p.ProviderError) as e:
        await prov.complete(MSGS, None)
    assert e.value.code == "unexpected_redirect" and len(rec.requests) == 1
