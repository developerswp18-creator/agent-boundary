"""Sign-in throttling shared by every API worker (Phase 005.2).

State lives in PostgreSQL (``login_throttle``), so the limit holds across processes without a
separate service. Two counters apply to each sign-in attempt: one per username and one per client
address. Keys are SHA-256 prefixes, so a password typed into the username field is never stored.

An attempt is counted *before* the password is checked, in one atomic upsert, so concurrent
attempts cannot exceed the limit: with ``max_attempts = 5`` exactly five attempts per window are
verified and the rest are refused with 429 without running the password hash. The lock expires
by itself (no permanent lockout). A successful sign-in resets the username counter and gives
back only its own attempt on the address counter, so an attacker cannot clear failures from an
address by signing in with their own account.

Unknown and known usernames are throttled identically, so responses do not reveal which exist.
"""

from __future__ import annotations

import hashlib
import ipaddress
from dataclasses import dataclass

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncConnection


@dataclass(frozen=True)
class Verdict:
    allowed: bool
    retry_after_s: int = 0
    newly_locked: tuple[str, ...] = ()


def _key(kind: str, value: str) -> str:
    return f"{kind}:{hashlib.sha256(value.encode('utf-8')).hexdigest()[:32]}"


def user_key(username: str) -> str:
    return _key("user", username.strip().lower())


def addr_key(address: str) -> str:
    return _key("addr", address)


def client_address(peer: str | None, forwarded_for: str | None,
                   trusted_proxies: list[str]) -> str:
    """The peer address, or the right-most untrusted X-Forwarded-For hop behind trusted proxies."""
    peer = peer or "unknown"
    nets = []
    for p in trusted_proxies:
        try:
            nets.append(ipaddress.ip_network(p, strict=False))
        except ValueError:
            continue

    def trusted(a: str) -> bool:
        try:
            ip = ipaddress.ip_address(a)
        except ValueError:
            return False
        return any(ip in n for n in nets)

    if not forwarded_for or not trusted(peer):
        return peer
    hops = [h.strip() for h in forwarded_for.split(",") if h.strip()]
    for hop in reversed(hops):
        if not trusted(hop):
            return hop
    return peer


# A counter starts a fresh window when its lock has ended, or when it was never locked and its
# window has passed.
_FRESH = ("((t.locked_until IS NOT NULL AND t.locked_until <= now()) OR (t.locked_until IS NULL"
          " AND t.window_started <= now() - make_interval(secs => :w)))")
_COUNT = text(f"""
INSERT INTO login_throttle AS t (key, attempts, window_started)
VALUES (:k, 1, now())
ON CONFLICT (key) DO UPDATE SET
  attempts = CASE WHEN {_FRESH} THEN 1 ELSE t.attempts + 1 END,
  window_started = CASE WHEN {_FRESH} THEN now() ELSE t.window_started END,
  locked_until = CASE WHEN {_FRESH} THEN NULL ELSE t.locked_until END
RETURNING attempts,
  CASE WHEN locked_until > now() THEN ceil(extract(epoch FROM locked_until - now()))::int END
""")  # noqa: S608 - fixed SQL fragment, no user input

_LOCK = text("""
UPDATE login_throttle SET locked_until = now() + make_interval(secs => :l)
WHERE key = :k AND (locked_until IS NULL OR locked_until <= now())
RETURNING ceil(extract(epoch FROM locked_until - now()))::int
""")


async def count_attempt(conn: AsyncConnection, limits: list[tuple[str, int]], window_s: int,
                        lockout_s: int) -> Verdict:
    """Count one attempt against each ``(key, max_attempts)``. Commit before verifying.

    Keys are processed in sorted order so concurrent transactions lock rows consistently.
    """
    retry = 0
    newly: list[str] = []
    for key, maximum in sorted(limits):
        attempts, locked_for = (await conn.execute(_COUNT, {"k": key, "w": window_s})).one()
        if locked_for:
            retry = max(retry, int(locked_for))
            continue
        if attempts > maximum:
            got = (await conn.execute(_LOCK, {"k": key, "l": lockout_s})).scalar_one_or_none()
            if got is not None:
                newly.append(key)
                retry = max(retry, int(got))
            else:  # another worker locked it first
                retry = max(retry, lockout_s)
    return Verdict(allowed=retry == 0, retry_after_s=retry, newly_locked=tuple(newly))


async def refund(conn: AsyncConnection, key: str) -> None:
    """Give back the attempt a successful sign-in used (address counters are never reset)."""
    await conn.execute(text("UPDATE login_throttle SET attempts = greatest(attempts - 1, 0)"
                            " WHERE key = :k AND locked_until IS NULL"), {"k": key})


async def reset(conn: AsyncConnection, key: str) -> None:
    await conn.execute(text("DELETE FROM login_throttle WHERE key = :k"), {"k": key})


async def cleanup(conn: AsyncConnection, window_s: int) -> int:
    """Delete counters whose window and lock have both ended. Returns the number removed."""
    rows = (await conn.execute(text(
        "DELETE FROM login_throttle WHERE window_started <= now() - make_interval(secs => :w)"
        " AND (locked_until IS NULL OR locked_until <= now()) RETURNING key"),
        {"w": window_s})).all()
    return len(rows)


def kinds(keys: tuple[str, ...]) -> list[str]:
    return sorted({k.split(":", 1)[0] for k in keys})

