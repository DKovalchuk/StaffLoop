#!/usr/bin/env bash
# T01 skeleton: database dump + generated-document archive, with checksums.
# T13 completes restore verification and the production runbook.
set -euo pipefail

cd "$(dirname "$0")/.."
mkdir -p backups
STAMP="$(date -u +%Y%m%dT%H%M%SZ)"
DUMP="backups/staffloop_${STAMP}.dump"

docker compose -f compose.prod.yaml --env-file .env.prod exec -T db \
  pg_dump -U "${POSTGRES_USER:-staffloop}" -d "${POSTGRES_DB:-staffloop}" -Fc > "${DUMP}"
sha256sum "${DUMP}" > "${DUMP}.sha256"

# The documents volume is a named volume; archive it if it exists.
if docker volume inspect staffloop-prod_documents_data >/dev/null 2>&1; then
  DOCS="backups/documents_${STAMP}.tar.gz"
  docker run --rm -v staffloop-prod_documents_data:/data:ro -v "$(pwd)/backups:/backup" \
    alpine:3.20 tar -czf "/backup/$(basename "${DOCS}")" -C /data .
  sha256sum "${DOCS}" > "${DOCS}.sha256"
fi

echo "backup written: ${DUMP}"
