#!/bin/sh
# Generates throwaway local secrets on first run, then starts the stack.
set -eu
cd "$(dirname "$0")"
mkdir -p ../.docker-data
ENVF=../.docker-data/env
if [ ! -f "$ENVF" ]; then
  umask 077
  gen() { head -c 24 /dev/urandom | base64 | tr -d '/+=\n'; }
  {
    echo "POSTGRES_PASSWORD=$(gen)"
    echo "AB_APP_DB_PASSWORD=$(gen)"
    echo "AB_UPSTREAM_DB_PASSWORD=$(gen)"
    echo "AB_METRICS_TOKEN=$(gen)"
  } > "$ENVF"
fi
exec docker compose --env-file "$ENVF" -f compose.yaml --profile harness up --build --wait "$@"
