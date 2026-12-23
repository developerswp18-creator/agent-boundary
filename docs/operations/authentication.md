# Operator sign-in throttling

Implemented in `apps/api/src/agent_boundary/services/throttle.py`, used by `POST /v1/auth/login`, stored in the `login_throttle` table (migration 0003). Shared by every API worker through PostgreSQL; no extra service.

## Behavior

| Item | Behavior |
|------|----------|
| Counters | One per username (`user:` + SHA-256 prefix of the lower-cased name) and one per client address (`addr:` + SHA-256 prefix). Raw usernames and addresses are not stored |
| Counting | Each attempt is counted in one atomic upsert and committed **before** the password is checked, so concurrent attempts on any worker cannot exceed the limit |
| Over the limit | HTTP 429, `{"detail": {"code": "too_many_attempts", ...}}`, `Retry-After` in seconds. The password is not hashed, which bounds CPU use |
| Recovery | The lock expires after the lockout period; the next attempt starts a fresh window. There is no permanent lockout |
| Success | Resets the username counter and gives back only its own attempt on the address counter, so an attacker cannot clear an address's failures with their own account |
| Enumeration | Known and unknown usernames are counted and answered identically (401 then 429) |
| Audit | `operator.login_failed` for each verified failure (at most the limit per window per username) and one `operator.login_throttled` when a lock starts. Throttled attempts write nothing to the ledger. Events carry a 16-hex username hash, never the name or password |
| Cleanup | The sweeper deletes counters whose window and lock have ended |

## Configuration

| Variable | Default | Meaning |
|----------|---------|---------|
| `AB_LOGIN_MAX_ATTEMPTS` | 5 | Attempts per username per window |
| `AB_LOGIN_ADDRESS_MAX_ATTEMPTS` | 50 | Attempts per client address per window (successful sign-ins are refunded) |
| `AB_LOGIN_WINDOW_S` | 300 | Counting window, seconds |
| `AB_LOGIN_LOCKOUT_S` | 300 | Lock duration, seconds |
| `AB_TRUSTED_PROXIES` | `[]` | JSON list of IPs or CIDRs whose `X-Forwarded-For` is trusted |

## Client address

The address is the TCP peer, unless the peer is a configured trusted proxy; then it is the right-most `X-Forwarded-For` hop that is not itself trusted. `X-Forwarded-For` from anyone else is ignored, so it cannot be used to evade the username limit (tested).

In the compose setup the browser reaches the API through the Next.js server, so the API sees the web server as the peer and all browser sign-ins share one address counter. That is why successful sign-ins are refunded and the address limit is higher than the username limit. If the web server is placed behind a trusted proxy that sets `X-Forwarded-For`, list that proxy in `AB_TRUSTED_PROXIES`. Whether Next.js forwards the browser address in its rewrites has not been verified.

## Limits of this design

- An attacker with many source addresses is bounded per address and per username, not globally; ledger growth is bounded per counter, not in total.
- A burst of more than the address limit of simultaneous legitimate sign-ins from one address would lock that address for the lockout period.
