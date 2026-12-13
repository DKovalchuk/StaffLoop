#!/usr/bin/env bash
# Verify a dump checksum, restore it into a throwaway database and verify the audit chain.
# The production database is never touched; the check database is dropped after success.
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

# The matching documents archive is part of the backup pair; verify it when present.
NAME="$(basename "${FILE}")"
STAMP="${NAME#staffloop_}"
STAMP="${STAMP%.dump}"
DOCS="backups/documents_${STAMP}.tar.gz"
if [[ -f "${DOCS}" ]]; then
  if [[ ! -f "${DOCS}.sha256" ]]; then
    echo "missing checksum: ${DOCS}.sha256" >&2
    exit 2
  fi
  sha256sum -c "${DOCS}.sha256"
  tar -tzf "${DOCS}" >/dev/null
  echo "documents archive verified: ${DOCS}"
fi

docker compose -f compose.prod.yaml --env-file .env.prod exec -T db \
  psql -U "${POSTGRES_USER:-staffloop}" -d postgres -c "DROP DATABASE IF EXISTS staffloop_restore_check;"
docker compose -f compose.prod.yaml --env-file .env.prod exec -T db \
  psql -U "${POSTGRES_USER:-staffloop}" -d postgres -c "CREATE DATABASE staffloop_restore_check;"
docker compose -f compose.prod.yaml --env-file .env.prod exec -T db \
  pg_restore -U "${POSTGRES_USER:-staffloop}" -d staffloop_restore_check --no-owner --no-privileges < "${FILE}"

# The restored rows include the append-only hash chain; verify it with the application
# adapter. DATABASE_URL is the app service DSN from compose, so no secret is printed here.
docker compose -f compose.prod.yaml --env-file .env.prod run --rm --no-deps -T \
  -e RESTORE_DATABASE=staffloop_restore_check app python - <<'PY'
import os

from sqlalchemy import create_engine, make_url
from sqlalchemy.orm import Session

from staffloop.infrastructure.audit.sql import SqlAuditLog

url = make_url(os.environ["DATABASE_URL"]).set(database=os.environ["RESTORE_DATABASE"])
with Session(create_engine(url)) as session:
    verification = SqlAuditLog(session).verify()
print(f"audit chain: ok={verification.ok} checked={verification.checked}")
if not verification.ok:
    raise SystemExit(
        f"audit chain broken at sequence {verification.first_broken_seq}: {verification.reason}"
    )
PY

docker compose -f compose.prod.yaml --env-file .env.prod exec -T db \
  psql -U "${POSTGRES_USER:-staffloop}" -d postgres -c "DROP DATABASE IF EXISTS staffloop_restore_check;"
echo "restore checked: dump checksum, documents archive (if present), pg_restore and audit chain"
