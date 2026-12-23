#!/bin/sh
# One-shot database initialization as the owner role (compose service `migrate`).
# Idempotent: migrations apply only what is missing, the ab_app password is (re)set, fixtures use
# IF NOT EXISTS / ON CONFLICT. Any failure exits non-zero, and the api does not start.
set -eu
: "${POSTGRES_PASSWORD:?}" "${AB_APP_DB_PASSWORD:?}" "${AB_UPSTREAM_DB_PASSWORD:?}"

# Password of the read-only evidence role (security analyst upstream). Generated once in the
# data volume, so existing .docker-data/env files need no new variable.
[ -f /data/evidence-db.secret ] || ab-admin gen-secret /data/evidence-db.secret
export AB_EVIDENCE_DB_PASSWORD_FILE=/data/evidence-db.secret

ab-admin migrate
ab-admin init-db
python -m ab_upstreams.fixtures
echo "database initialization complete"
