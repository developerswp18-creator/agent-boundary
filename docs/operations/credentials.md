# Operator Credentials: Rotation and Redaction

## Development credentials

`infra/dev-up.sh` generates throwaway infrastructure secrets in `.docker-data/env` (mode 0600, git-ignored). On first start the API creates one operator per role (`dev-admin`, `dev-author`, `dev-publisher`, `dev-issuer`, `dev-approver`, `dev-auditor`) with random passwords and writes them to `/data/credentials.tsv` inside the `apidata` volume (mode 0600). Nothing here is committed. `.docker-data/`, `.cache/`, `*.key`, `*.pem` and `.env` are ignored and a test fails if a secret-shaped string or a credentials file is tracked.

## Rotate without deleting anything

`ab-admin` runs inside the running `api` container with `docker compose exec`. The compose file declares the non-secret settings it needs (`AB_DB_HOST`, `AB_DB_NAME`, `AB_DB_USER`, `AB_SIGNING_KEY_FILE`, ...) and the application password comes from the container environment, so no extra `-e` flags are needed. Phase 004 failed here with `KeyError: 'AB_DATABASE_URL'` because the entrypoint exported the URL only inside its own process tree.

The CLI connects as the least-privileged application role (`ab_app`). It never uses `POSTGRES_PASSWORD` and refuses privileged roles. If configuration is missing it exits with code 2, names the missing variable and prints a hint, without printing any secret. Exit code 3 means the output file already exists and was left untouched.

```sh
# new random passwords for every dev-* operator, written to a NEW file (refuses to overwrite)
docker compose --env-file .docker-data/env -f infra/compose.yaml exec -T api \
  ab-admin rotate-dev-credentials --out /data/credentials-$(date +%Y%m%d%H%M).tsv
# copy the new file out, then delete or archive the old file yourself
docker compose --env-file .docker-data/env -f infra/compose.yaml exec -T api cat /data/credentials-<stamp>.tsv > .docker-data/credentials.tsv
chmod 600 .docker-data/credentials.tsv
```

One operator, with a password you choose (read from `AB_ADMIN_PASSWORD` or a prompt, never from argv):

```sh
docker compose ... exec -e AB_ADMIN_PASSWORD='...' api ab-admin rotate-password dev-auditor
docker compose ... exec api ab-admin revoke-sessions dev-auditor      # end sessions only
```

Effects: the password hash is replaced and every active session of that operator ends in the same transaction. The ledger records `operator.password_rotated` with the operator id and the number of sessions ended, and never the password. Existing events, checkpoints, databases and volumes are untouched. The API's CSRF secret is per process, so restarting the API also invalidates all CSRF tokens (not sessions).

Rotating infrastructure secrets (`POSTGRES_PASSWORD`, `AB_APP_DB_PASSWORD`) changes database roles and needs a planned restart. It is not automated, because doing it wrongly can lock the stack out.

## Where secrets must not appear

| Place | Control | Test |
|-------|---------|------|
| Logs | `RedactingFilter` on all handlers masks task and session tokens, bearer values, `password=`-style pairs, passwords in database URLs and PEM blocks | `test_secret_shapes_are_redacted`, `test_log_filter_redacts_message_arguments_and_exceptions` |
| Evidence events | Events carry hashes and ids only | `test_secret_canaries_never_appear_in_evidence_or_responses`, `test_rotation_ends_sessions_and_old_password_stops_working` |
| Verification reports | Scrubbed, and the writer refuses to write a report containing a known credential | `test_reports_are_generated_from_recorded_steps_and_scrub_secrets`, `test_writer_refuses_a_report_containing_a_credential` |
| Version control | Tracked-file scan for token, key and cloud-credential shapes | `test_no_secret_shaped_strings_in_tracked_files` |
| Upstream processes | Environment is an allow-list of variable names | `test_upstream_environment_is_an_explicit_allow_list` |

Limit: redaction is pattern-based. A secret with no recognizable shape in a free-text log line would not be masked, so code must keep secrets out of messages in the first place.

## Database privilege separation

The compose stack runs owner-privileged work in a one-shot `migrate` service (`infra/docker/migrate-entrypoint.sh`): `ab-admin migrate`, `ab-admin init-db` (sets the `ab_app` login) and the synthetic fixtures. Only that service receives `POSTGRES_PASSWORD`. It exits, and the `api` service starts only after it completed successfully (`depends_on: condition: service_completed_successfully`); a failed migration therefore prevents startup. The long-running `api` container connects as `ab_app` only and has no owner password, so `ab-admin migrate` inside it fails with a configuration error by design. Every step is idempotent, so existing volumes, databases and evidence are reused as they are.

## Session secret (CSRF)

CSRF tokens are HMAC values derived from a shared secret file, `AB_SESSION_SECRET_FILE` (`/data/session.secret` in the `apidata` volume, created once by the api entrypoint with `ab-admin gen-secret`, mode 0600, at least 32 bytes). Every API worker reads the same file, so a token issued by one worker is valid on the others and after restarts. Without the setting, each process uses a random key and logs a warning; that is only suitable for a single process.

Rotation: stop the api, move the file aside, start the api (a new file is generated). Effects: every CSRF token becomes invalid, so open browser tabs must reload; sessions are stored in the database and stay valid; nothing in the ledger changes. Keep the old file until all workers use the new one; workers with different files reject each other's tokens (tested in `test_restarted_worker_keeps_sessions_and_csrf_and_a_new_secret_invalidates_csrf`).

Cookies: the session cookie is HttpOnly and SameSite=Lax. `AB_SECURE_COOKIES` defaults to true; the compose stack sets it to false because it serves plain HTTP on 127.0.0.1. Any deployment reachable over a network must use HTTPS with `AB_SECURE_COOKIES=true`.
