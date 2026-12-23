"""Runtime configuration. Validated at startup; no secret has a default (core-slice 8)."""

from __future__ import annotations

from pathlib import Path

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="AB_", extra="ignore")

    database_url: str = ""
    signing_key_file: Path
    session_secret_file: Path | None = None
    fixtures_root: Path | None = None
    fixtures_database_url: str | None = None
    allowed_hosts: list[str] = Field(default_factory=lambda: ["localhost:*", "127.0.0.1:*"])
    allowed_origins: list[str] = Field(
        default_factory=lambda: ["http://localhost:*", "http://127.0.0.1:*"]
    )
    upstream_timeout_s: float = Field(default=15.0, gt=0, le=300)
    max_body_bytes: int = Field(default=256 * 1024, gt=0, le=4 * 1024 * 1024)
    max_result_bytes: int = Field(default=1024 * 1024, gt=0)
    task_concurrency: int = Field(default=4, gt=0, le=64)
    max_task_ttl_s: int = Field(default=3600, gt=0, le=86400)
    approval_ttl_s: int = Field(default=600, gt=0, le=3600)
    session_ttl_s: int = Field(default=8 * 3600, gt=0)
    allow_self_approval: bool = False
    secure_cookies: bool = True
    cookie_domain: str | None = None
    checkpoint_every: int = Field(default=100, gt=0)
    checkpoint_idle_s: float = Field(default=5.0, gt=0)
    signer_stale_after_s: float = Field(default=60.0, gt=0)
    @model_validator(mode="before")
    @classmethod
    def _resolve_database_url(cls, data: dict) -> dict:
        """Fill the URL from the shared resolver unless one was given explicitly."""
        if not data.get("database_url"):
            from agent_boundary.runtime_config import ConfigError, app_database_url, sanitize

            try:
                data = {**data, "database_url": app_database_url()}
            except ConfigError as exc:
                raise ValueError(sanitize(str(exc))) from None
        return data

    sweep_interval_s: float = Field(default=10.0, gt=0)
    heartbeat_s: float = Field(default=5.0, gt=0)
    metrics_token: str | None = None
    # Sign-in throttling (services/throttle.py). Counted per username and per client address.
    login_max_attempts: int = Field(default=5, gt=0, le=1000)
    login_address_max_attempts: int = Field(default=50, gt=0, le=100000)
    login_window_s: int = Field(default=300, gt=0, le=86400)
    login_lockout_s: int = Field(default=300, gt=0, le=86400)
    # OpenTelemetry tracing (observability/tracing.py): none | console | otlp.
    otel_exporter: str = Field(default="none", pattern=r"^(none|console|otlp)$")
    otel_endpoint: str | None = None  # OTLP/HTTP traces URL, e.g. http://127.0.0.1:4318/v1/traces
    otel_sample_ratio: float = Field(default=1.0, ge=0.0, le=1.0)
    otel_service_name: str = Field(default="agent-boundary-api", max_length=64)
    otel_max_queue: int = Field(default=2048, gt=0, le=100_000)
    otel_export_timeout_s: float = Field(default=5.0, gt=0, le=60)
    # Proxies (IPs or CIDRs) whose X-Forwarded-For is trusted for the client address.
    trusted_proxies: list[str] = Field(default_factory=list)
    alert_denial_threshold: int = Field(default=5, gt=0)
    alert_denial_window_s: int = Field(default=60, gt=0)
    alert_approval_backlog_s: int = Field(default=300, gt=0)
