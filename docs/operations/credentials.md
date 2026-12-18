# Operator Credentials: Rotation and Redaction

## Development credentials

`infra/dev-up.sh` generates throwaway infrastructure secrets in `.docker-data/env` (mode 0600, git-ignored). On first start the API creates one operator per role (`dev-admin`, `dev-author`, `dev-publisher`, `dev-issuer`, `dev-approver`, `dev-auditor`) with random passwords and writes them to `/data/credentials.tsv` inside the `apidata` volume (mode 0600). Nothing here is committed. `.docker-data/`, `.cache/`, `*.key`, `*.pem` and `.env` are ignored and a test fails if a secret-shaped string or a credentials file is tracked.

## Rotate without deleting anything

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
