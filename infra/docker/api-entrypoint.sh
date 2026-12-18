#!/bin/sh
# Starts the API: migrate, enable the app role, create fixtures and keys on first run.
# Database location and the application role come from the container environment declared in
# infra/compose.yaml; URLs are built in Python from components so reserved characters in
# passwords are quoted correctly. Nothing here exports a ready-made URL for other processes.
set -eu
: "${POSTGRES_PASSWORD:?}" "${AB_APP_DB_PASSWORD:?}" "${AB_UPSTREAM_DB_PASSWORD:?}"

ab-admin migrate
ab-admin init-db
python -m ab_upstreams.fixtures
[ -f "$AB_SIGNING_KEY_FILE" ] || ab-admin gen-key "$AB_SIGNING_KEY_FILE"
if [ ! -f /data/credentials.tsv ]; then
  ab-admin bootstrap-dev --out /data/credentials.tsv
fi

# The upstream process receives this through its environment allow-list. The password is
# percent-encoded here and never printed.
AB_FIXTURES_DATABASE_URL="$(python -c 'import os, urllib.parse as u; print("postgresql://ab_upstream:%s@%s:5432/%s" % (u.quote(os.environ["AB_UPSTREAM_DB_PASSWORD"], safe=""), os.environ["AB_DB_HOST"], os.environ["AB_DB_NAME"]))')"
export AB_FIXTURES_DATABASE_URL
exec uvicorn --factory agent_boundary.api.app:create_app --host 0.0.0.0 --port 8000 \
  --no-server-header
