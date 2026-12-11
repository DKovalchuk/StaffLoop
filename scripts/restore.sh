#!/usr/bin/env bash
# T01 skeleton: verify a dump checksum and restore into a throwaway database.
# T13 completes live restore and smoke verification.
set -euo pipefail

cd "$(dirname "$0")/.."
FILE="${1:-}"
if [[ -z "${FILE}" || ! -f "${FILE}" ]]; then
  echo "usage: $0 backups/staffloop_<stamp>.dump" >&2
  exit 2
fi
if [[ ! -f "${FILE}.sha256" ]]; then
  echo "missing checksum: ${FILE}.sha256" >&2
  exit 2
fi
sha256sum -c "${FILE}.sha256"

docker compose -f compose.prod.yaml --env-file .env.prod exec -T db \
  psql -U "${POSTGRES_USER:-staffloop}" -d postgres -c "DROP DATABASE IF EXISTS staffloop_restore_check;"
docker compose -f compose.prod.yaml --env-file .env.prod exec -T db \
  psql -U "${POSTGRES_USER:-staffloop}" -d postgres -c "CREATE DATABASE staffloop_restore_check;"
docker compose -f compose.prod.yaml --env-file .env.prod exec -T db \
  pg_restore -U "${POSTGRES_USER:-staffloop}" -d staffloop_restore_check --no-owner --no-privileges < "${FILE}"
echo "restore check completed; live restore is T13"
