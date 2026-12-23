#!/bin/sh
# One-shot database initialization as the owner role (compose service `migrate`).
# Idempotent: migrations apply only what is missing, the ab_app password is (re)set, fixtures use
# IF NOT EXISTS / ON CONFLICT. Any failure exits non-zero, and the api does not start.
set -eu
: "${POSTGRES_PASSWORD:?}" "${AB_APP_DB_PASSWORD:?}" "${AB_UPSTREAM_DB_PASSWORD:?}"

ab-admin migrate
ab-admin init-db
python -m ab_upstreams.fixtures
echo "database initialization complete"
