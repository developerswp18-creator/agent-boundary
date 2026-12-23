"""Database configuration shared by the API process and the administration CLI.

The old approach exported a ready-made URL from the container entrypoint, which a later
``docker compose exec`` process never sees. Configuration is now resolved from the container's
declared environment by one function, and URLs are built from components so reserved
characters in passwords are quoted correctly.

Rules enforced here:

* Runtime and administration commands use the **application role only**. A privileged role
  (the database owner or superuser) is refused, and the owner password is never used as a
  fallback. Owner access is a separate, explicit function used only by migration and init.
* Errors name variables, never values.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from pathlib import Path

from sqlalchemy.engine import URL, make_url

PRIVILEGED_ROLES = frozenset({"ab_owner", "postgres", "root", "admin", "superuser"})
DRIVER = "postgresql+asyncpg"


class ConfigError(Exception):
    """A configuration problem. The message is safe to print: it never contains a secret."""

    def __init__(self, message: str, missing: list[str] | None = None) -> None:
        super().__init__(message)
        self.missing = missing or []


def _read(env: Mapping[str, str], name: str) -> str | None:
    """Value of ``NAME``, or the contents of the file named by ``NAME_FILE``."""
    direct = env.get(name)
    if direct:
        return direct
    path = env.get(f"{name}_FILE")
    if path:
        try:
            return Path(path).read_text(encoding="utf-8").strip() or None
        except OSError as exc:
            raise ConfigError(f"{name}_FILE is set but cannot be read ({exc.strerror})") from exc
    return None


def _component_url(env: Mapping[str, str], *, user: str, password: str) -> str:
    host, name = _read(env, "AB_DB_HOST"), _read(env, "AB_DB_NAME")
    missing = [n for n, v in (("AB_DB_HOST", host), ("AB_DB_NAME", name)) if not v]
    if missing:
        raise ConfigError("database location is not configured", missing)
    port_raw = _read(env, "AB_DB_PORT") or "5432"
    if not port_raw.isdigit() or not 0 < int(port_raw) < 65536:
        raise ConfigError("AB_DB_PORT must be a port number")
    return URL.create(DRIVER, username=user, password=password, host=host,
                      port=int(port_raw), database=name).render_as_string(hide_password=False)


def app_database_url(env: Mapping[str, str] | None = None) -> str:
    """URL for the least-privilege application role. Never falls back to the owner."""
    env = os.environ if env is None else env
    explicit = _read(env, "AB_DATABASE_URL")
    if explicit:
        try:
            url = make_url(explicit)
        except Exception as exc:
            raise ConfigError("AB_DATABASE_URL is not a valid database URL") from exc
        if (url.username or "").lower() in PRIVILEGED_ROLES:
            raise ConfigError("AB_DATABASE_URL names a privileged database role; the "
                              "application and admin CLI must use the application role")
        return explicit
    user = _read(env, "AB_DB_USER") or "ab_app"
    if user.lower() in PRIVILEGED_ROLES:
        raise ConfigError("AB_DB_USER names a privileged database role; the application and "
                          "admin CLI must use the application role")
    password = _read(env, "AB_DB_PASSWORD") or _read(env, "AB_APP_DB_PASSWORD")
    if not password:
        raise ConfigError("the application database password is not configured",
                          ["AB_APP_DB_PASSWORD (or AB_DB_PASSWORD, or AB_DATABASE_URL)"])
    return _component_url(env, user=user, password=password)


def owner_database_url(env: Mapping[str, str] | None = None) -> str:
    """URL for the database owner. Only migration and initialization may call this."""
    env = os.environ if env is None else env
    explicit = _read(env, "AB_MIGRATION_DATABASE_URL")
    if explicit:
        return explicit
    password = _read(env, "AB_OWNER_DB_PASSWORD") or _read(env, "POSTGRES_PASSWORD")
    if not password:
        raise ConfigError("the database owner password is not configured",
                          ["AB_OWNER_DB_PASSWORD (or POSTGRES_PASSWORD)"])
    return _component_url(env, user=_read(env, "AB_OWNER_DB_USER") or "ab_owner",
                          password=password)


def app_password(env: Mapping[str, str] | None = None) -> str:
    """The application role's password, for initialization only."""
    env = os.environ if env is None else env
    pw = _read(env, "AB_DB_PASSWORD") or _read(env, "AB_APP_DB_PASSWORD")
    if not pw:
        raise ConfigError("the application database password is not configured",
                          ["AB_APP_DB_PASSWORD"])
    return pw


def evidence_password(env: Mapping[str, str] | None = None) -> str | None:
    """Password for the read-only ``ab_evidence`` role (``AB_EVIDENCE_DB_PASSWORD`` or
    ``AB_EVIDENCE_DB_PASSWORD_FILE``). None leaves the role without a login."""
    env = os.environ if env is None else env
    return _read(env, "AB_EVIDENCE_DB_PASSWORD")


def secret_values(env: Mapping[str, str] | None = None) -> list[str]:
    """Configured secret values, used only to scrub them from messages."""
    env = os.environ if env is None else env
    names = ("AB_APP_DB_PASSWORD", "AB_DB_PASSWORD", "POSTGRES_PASSWORD", "AB_OWNER_DB_PASSWORD",
             "AB_UPSTREAM_DB_PASSWORD", "AB_ADMIN_PASSWORD", "AB_METRICS_TOKEN",
             "AB_AGENT_API_KEY", "AB_EVIDENCE_DB_PASSWORD")
    return [v for n in names if (v := env.get(n)) and len(v) >= 4]


def sanitize(message: str, env: Mapping[str, str] | None = None) -> str:
    """Remove configured secrets and URL passwords from an error message."""
    from agent_boundary.observability.redaction import redact

    for s in secret_values(env):
        message = message.replace(s, "[REDACTED]")
    return redact(message)
