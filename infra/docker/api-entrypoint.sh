#!/bin/sh
# Starts the API as the least-privileged application role. Migrations, the ab_app login and the
# fixtures are done before this by the one-shot `migrate` service, which holds the owner password.
# Database location and the application role come from the container environment declared in
# infra/compose.yaml; URLs are built in Python from components so reserved characters in
# passwords are quoted correctly. Nothing here exports a ready-made URL for other processes.
set -eu
: "${AB_APP_DB_PASSWORD:?}" "${AB_UPSTREAM_DB_PASSWORD:?}"

[ -f "$AB_SIGNING_KEY_FILE" ] || ab-admin gen-key "$AB_SIGNING_KEY_FILE"
# Shared by every API worker for CSRF tokens; created once, kept in the data volume.
[ -f "$AB_SESSION_SECRET_FILE" ] || ab-admin gen-secret "$AB_SESSION_SECRET_FILE"
if [ ! -f /data/credentials.tsv ]; then
  ab-admin bootstrap-dev --out /data/credentials.tsv
fi

# The upstream process receives this through its environment allow-list. The password is
# percent-encoded here and never printed.
AB_FIXTURES_DATABASE_URL="$(python -c 'import os, urllib.parse as u; print("postgresql://ab_upstream:%s@%s:5432/%s" % (u.quote(os.environ["AB_UPSTREAM_DB_PASSWORD"], safe=""), os.environ["AB_DB_HOST"], os.environ["AB_DB_NAME"]))')"
export AB_FIXTURES_DATABASE_URL
# Read-only evidence role for the evidence upstream (security analyst). Its password is generated
# by the migrate service in the data volume; without it the evidence upstream cannot connect.
if [ -r /data/evidence-db.secret ]; then
  AB_EVIDENCE_DATABASE_URL="$(python -c 'import os, urllib.parse as u; print("postgresql://ab_evidence:%s@%s:5432/%s" % (u.quote(open("/data/evidence-db.secret").read().strip(), safe=""), os.environ["AB_DB_HOST"], os.environ["AB_DB_NAME"]))')"
  export AB_EVIDENCE_DATABASE_URL
fi
exec uvicorn --factory agent_boundary.api.app:create_app --host 0.0.0.0 --port 8000 \
  --no-server-header
