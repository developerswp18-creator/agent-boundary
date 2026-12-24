"""OpenAI-compatible chat-completions provider adapter (agent-runtime design section 2).

One adapter serves any provider that implements ``POST {base_url}/chat/completions`` with
function tools (GroqCloud, OpenAI, local servers). ``flavor="groq"`` adds GroqCloud's
``include_reasoning=false`` (the model's private reasoning is never requested or stored) and
``reasoning_effort`` for gpt-oss models; ``openai-compatible`` sends only standard fields.

Only function tools defined by Agent Boundary are sent. Provider-hosted tools (browsing, code
execution, remote MCP) are never requested, and tool calls naming anything else are rejected by
the runner.

Retries apply to the model request only (it has no side effects): HTTP 429 (honouring
``retry-after`` up to a cap), 5xx, timeouts, network errors, and malformed or empty replies.
Tool calls are never retried here. Errors are reported as fixed codes; provider bodies are not
echoed, so a key or prompt reflected in an error message cannot leak.
"""

from __future__ import annotations

import asyncio
import json
import random
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx

from agent_boundary.config import Settings
from agent_boundary.observability import tracing


class ProviderError(Exception):
    """A model request that did not produce a usable reply. ``code`` is safe to show."""

    def __init__(self, code: str, retryable: bool, status: int | None = None,
                 retry_after_s: float | None = None) -> None:
        super().__init__(code)
        self.code, self.retryable, self.status, self.retry_after_s = (code, retryable, status,
                                                                      retry_after_s)
        self.attempts = 0


@dataclass(frozen=True)
class ToolCallRequest:
    id: str
    name: str
    arguments: str  # raw JSON text from the model; validated by the runner


@dataclass(frozen=True)
class ModelReply:
    content: str | None
    tool_calls: tuple[ToolCallRequest, ...]
    finish_reason: str | None
    prompt_tokens: int | None  # None when the provider did not report usage
    completion_tokens: int | None
    attempts: int
    duration_ms: int
    model: str


@dataclass(frozen=True)
class ProviderStatus:
    enabled: bool
    configured: bool
    provider: str
    model: str | None
    endpoint_host: str | None
    reason: str | None
    limits: dict[str, Any] = field(default_factory=dict)


def _api_key(settings: Settings) -> str | None:
    if settings.agent_api_key is not None and settings.agent_api_key.get_secret_value():
        return settings.agent_api_key.get_secret_value()
    path: Path | None = settings.agent_api_key_file
    if path is not None:
        try:
            value = path.read_text().strip()
        except OSError:
            return None
        return value or None
    return None


def status(settings: Settings) -> ProviderStatus:
    """What the agent runtime can do now. Never includes the key."""
    host = None
    if settings.agent_base_url:
        host = httpx.URL(settings.agent_base_url).host or None
    limits = {"max_model_requests": settings.agent_max_model_requests,
              "max_tool_calls": settings.agent_max_tool_calls,
              "max_duration_s": settings.agent_max_duration_s,
              "max_completion_tokens": settings.agent_max_completion_tokens}
    reason = None
    if not settings.agent_enabled:
        reason = "The agent runtime is disabled (AB_AGENT_ENABLED is not true)."
    elif not settings.agent_base_url:
        reason = "No provider endpoint is configured (AB_AGENT_BASE_URL)."
    elif not (settings.agent_base_url.startswith("https://")
              or httpx.URL(settings.agent_base_url).host in ("127.0.0.1", "localhost")):
        reason = "The provider endpoint must use https (plain http only for localhost)."
    elif not settings.agent_model:
        reason = "No model is configured (AB_AGENT_MODEL)."
    elif _api_key(settings) is None:
        reason = "No provider API key is configured (AB_AGENT_API_KEY or AB_AGENT_API_KEY_FILE)."
    return ProviderStatus(enabled=settings.agent_enabled, configured=reason is None,
                          provider=settings.agent_provider, model=settings.agent_model,
                          endpoint_host=host, reason=reason, limits=limits)


def build_request(settings: Settings, messages: list[dict[str, Any]],
                  tools: list[dict[str, Any]] | None, *, final_only: bool = False
                  ) -> dict[str, Any]:
    """The request body. ``final_only`` keeps the tool definitions (the history refers to them)
    but sets ``tool_choice="none"`` so the model must answer in text."""
    body: dict[str, Any] = {
        "model": settings.agent_model,
        "messages": messages,
        "temperature": settings.agent_temperature,
        "max_completion_tokens": settings.agent_max_completion_tokens,
        "stream": False,
    }
    if tools:
        body["tools"] = tools
        body["tool_choice"] = "none" if final_only else "auto"
        body["parallel_tool_calls"] = False
    if settings.agent_provider == "groq":
        body["include_reasoning"] = False
        if settings.agent_reasoning_effort:
            body["reasoning_effort"] = settings.agent_reasoning_effort
    return body


def parse_reply(data: Any, model: str, attempts: int, duration_ms: int) -> ModelReply:
    try:
        choice = data["choices"][0]
        msg = choice["message"]
    except (KeyError, IndexError, TypeError):
        raise ProviderError("malformed_response", retryable=True) from None
    if not isinstance(msg, dict):
        raise ProviderError("malformed_response", retryable=True)
    content = msg.get("content")
    if content is not None and not isinstance(content, str):
        raise ProviderError("malformed_response", retryable=True)
    calls: list[ToolCallRequest] = []
    for tc in msg.get("tool_calls") or []:
        try:
            if tc.get("type", "function") != "function":
                raise ProviderError("unsupported_tool_type", retryable=False)
            fn = tc["function"]
            name, args, cid = fn["name"], fn.get("arguments") or "{}", tc["id"]
        except (KeyError, TypeError, AttributeError):
            raise ProviderError("malformed_response", retryable=True) from None
        if not (isinstance(name, str) and isinstance(args, str) and isinstance(cid, str)):
            raise ProviderError("malformed_response", retryable=True)
        calls.append(ToolCallRequest(cid[:128], name[:128], args))
    if not calls and not (content or "").strip():
        raise ProviderError("empty_response", retryable=True)
    usage = data.get("usage") if isinstance(data, dict) else None

    def num(key: str) -> int | None:
        v = usage.get(key) if isinstance(usage, dict) else None
        return v if isinstance(v, int) and not isinstance(v, bool) and v >= 0 else None

    return ModelReply(content=content, tool_calls=tuple(calls),
                      finish_reason=choice.get("finish_reason"),
                      prompt_tokens=num("prompt_tokens"),
                      completion_tokens=num("completion_tokens"),
                      attempts=attempts, duration_ms=duration_ms,
                      model=str(data.get("model") or model)[:128])


def _classify(s: int, headers: httpx.Headers, raw: bytes) -> ProviderError:
    """Map an error response to a fixed code. Only ``error.code`` is read from the body."""
    code = None
    try:
        err = json.loads(raw).get("error", {})
        code = err.get("code") if isinstance(err, dict) else None
    except (ValueError, AttributeError):
        pass
    if 300 <= s < 400:
        return ProviderError("unexpected_redirect", retryable=False, status=s)
    if s in (401, 403):
        return ProviderError("provider_auth_failed", retryable=False, status=s)
    if s == 404:
        return ProviderError("model_or_endpoint_not_found", retryable=False, status=s)
    if s == 413:
        return ProviderError("request_too_large", retryable=False, status=s)
    if s == 429:
        ra = _retry_after(headers)
        return ProviderError("rate_limited", retryable=True, status=s, retry_after_s=ra)
    if s == 400 and code == "tool_use_failed":
        return ProviderError("invalid_tool_call_generated", retryable=True, status=s)
    if s == 400 and code == "model_decommissioned":
        return ProviderError("model_or_endpoint_not_found", retryable=False, status=s)
    if 400 <= s < 500:
        return ProviderError("request_rejected", retryable=False, status=s)
    return ProviderError("provider_unavailable", retryable=True, status=s)


def _retry_after(headers: httpx.Headers) -> float | None:
    for name, scale in (("retry-after-ms", 0.001), ("retry-after", 1.0)):
        v = headers.get(name)
        if v:
            try:
                return max(0.0, float(v) * scale)
            except ValueError:
                continue
    return None


class Provider:
    """Calls the configured chat-completions endpoint. Create one per run step."""

    def __init__(self, settings: Settings, transport: httpx.AsyncBaseTransport | None = None,
                 sleep: Any = asyncio.sleep) -> None:
        st = status(settings)
        if not st.configured:
            raise ProviderError("provider_not_configured", retryable=False)
        self.settings = settings
        self._key = _api_key(settings) or ""
        self._url = settings.agent_base_url.rstrip("/") + "/chat/completions"  # type: ignore[union-attr]
        self._transport = transport
        self._sleep = sleep

    async def complete(self, messages: list[dict[str, Any]],
                       tools: list[dict[str, Any]] | None, *,
                       final_only: bool = False) -> ModelReply:
        s = self.settings
        body = build_request(s, messages, tools, final_only=final_only)
        attempts = 0
        started = time.perf_counter()
        last: ProviderError | None = None
        timeout = httpx.Timeout(s.agent_request_timeout_s,
                                connect=min(10.0, s.agent_request_timeout_s))
        async with httpx.AsyncClient(transport=self._transport, timeout=timeout,
                                     follow_redirects=False) as client:
            while attempts <= s.agent_max_retries:
                attempts += 1
                with tracing.span("agent.model.request", **{
                        "ab.model": s.agent_model, "ab.provider": s.agent_provider,
                        "ab.attempt": attempts}) as sp:
                    try:
                        reply = await self._once(client, body, attempts, started)
                        tracing.set_attrs(sp, **{"ab.finish_reason": reply.finish_reason,
                                                 "ab.tokens_prompt": reply.prompt_tokens,
                                                 "ab.tokens_completion": reply.completion_tokens})
                        return reply
                    except ProviderError as exc:
                        tracing.set_attrs(sp, **{"ab.status_code": exc.status})
                        tracing.fail(sp, exc.code)
                        last = exc
                if not last.retryable or attempts > s.agent_max_retries:
                    break
                delay = min(s.agent_max_backoff_s, 0.5 * (2 ** (attempts - 1)))
                delay += random.uniform(0, 0.25)  # noqa: S311 - jitter, not security
                if last.retry_after_s is not None:
                    if last.retry_after_s > s.agent_max_backoff_s:
                        break  # quota or long rate limit: give up now rather than wait
                    delay = max(delay, last.retry_after_s)
                await self._sleep(delay)
        assert last is not None
        last.attempts = attempts
        raise last

    async def _once(self, client: httpx.AsyncClient, body: dict[str, Any], attempts: int,
                    started: float) -> ModelReply:
        s = self.settings
        headers = {"Authorization": f"Bearer {self._key}", "Content-Type": "application/json",
                   "Accept": "application/json"}
        try:
            async with client.stream("POST", self._url, json=body, headers=headers) as resp:
                raw = bytearray()
                async for chunk in resp.aiter_bytes():
                    raw.extend(chunk)
                    if len(raw) > s.agent_max_response_bytes:
                        raise ProviderError("response_too_large", retryable=False,
                                            status=resp.status_code)
                if resp.status_code != 200:
                    raise _classify(resp.status_code, resp.headers, bytes(raw))
        except httpx.TimeoutException:
            raise ProviderError("provider_timeout", retryable=True) from None
        except httpx.TransportError:
            raise ProviderError("provider_unreachable", retryable=True) from None
        try:
            data = json.loads(bytes(raw))
        except ValueError:
            raise ProviderError("malformed_response", retryable=True) from None
        return parse_reply(data, s.agent_model or "", attempts,
                           int((time.perf_counter() - started) * 1000))
