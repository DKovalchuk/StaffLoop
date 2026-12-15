#!/usr/bin/env bash
set -euo pipefail

: "${APP_URL:?set APP_URL to https://<app-fqdn>}"
: "${WAIT_PAGE_URL:=}"

for _ in $(seq 1 120); do
  code="$(curl -s -o /dev/null -w '%{http_code}' --max-time 15 "$APP_URL/readyz" || true)"
  if [ "$code" = "200" ]; then
    break
  fi
  sleep 2
done

curl -fsS --max-time 20 "$APP_URL/healthz" >/dev/null
curl -fsS --max-time 20 "$APP_URL/readyz" >/dev/null
curl -fsS --max-time 20 "$APP_URL/version" >/dev/null

if [ -n "$WAIT_PAGE_URL" ]; then
  curl -fsS --max-time 20 "$WAIT_PAGE_URL" >/dev/null
fi

echo "smoke: ok"
