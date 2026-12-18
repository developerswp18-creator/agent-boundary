#!/bin/sh
# Starts the API: migrate, enable the app role, create fixtures and keys on first run.
set -eu
: "${POSTGRES_PASSWORD:?}" "${AB_APP_DB_PASSWORD:?}" "${AB_UPSTREAM_DB_PASSWORD:?}"
export AB_MIGRATION_DATABASE_URL="postgresql+asyncpg://ab_owner:${POSTGRES_PASSWORD}@postgres:5432/ab"
export AB_DATABASE_URL="postgresql+asyncpg://ab_app:${AB_APP_DB_PASSWORD}@postgres:5432/ab"
export AB_SIGNING_KEY_FILE=/data/signing.key
export AB_FIXTURES_ROOT=/data/fixtures
export AB_FIXTURES_ADMIN_URL="postgresql://ab_owner:${POSTGRES_PASSWORD}@postgres:5432/ab"
export AB_FIXTURES_DATABASE_URL="postgresql://ab_upstream:${AB_UPSTREAM_DB_PASSWORD}@postgres:5432/ab"
export AB_UPSTREAM_LOG=/data/upstream.log

cd /app/apps/api
alembic -c alembic.ini upgrade head
cd /app
ab-admin init-db
python -m ab_upstreams.fixtures
[ -f "$AB_SIGNING_KEY_FILE" ] || ab-admin gen-key "$AB_SIGNING_KEY_FILE"
if [ ! -f /data/credentials.tsv ]; then
  ab-admin bootstrap-dev --out /data/credentials.tsv
fi
exec uvicorn --factory agent_boundary.api.app:create_app --host 0.0.0.0 --port 8000 \
  --no-server-header
