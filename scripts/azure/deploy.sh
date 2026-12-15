#!/usr/bin/env bash
set -euo pipefail

# Deploy/update the Azure demo from a digest-pinned image, then upload the
# always-available waiting page. No secrets are printed.

: "${IMAGE:?set IMAGE to ghcr.io/dkovalchuk/staffloop@sha256:...}"
: "${POSTGRES_PASSWORD:?set POSTGRES_PASSWORD}"
: "${STAFFLOOP_SECRET_KEY:?set STAFFLOOP_SECRET_KEY}"

AZURE_RESOURCE_GROUP="${AZURE_RESOURCE_GROUP:-rg-staffloop-demo}"
AZURE_LOCATION="${AZURE_LOCATION:-eastus}"
STORAGE_ACCOUNT_NAME="${STORAGE_ACCOUNT_NAME:-ststaffloopdemo}"
APP_NAME="${APP_NAME:-staffloop-demo}"
ENVIRONMENT_NAME="${ENVIRONMENT_NAME:-staffloop-demo-env}"
DEPLOYMENT_NAME="${DEPLOYMENT_NAME:-staffloop-demo}"

DATABASE_URL="postgresql+psycopg://staffloop:${POSTGRES_PASSWORD}@127.0.0.1:5432/staffloop"

az deployment group create \
  --resource-group "$AZURE_RESOURCE_GROUP" \
  --name "$DEPLOYMENT_NAME" \
  --template-file scripts/azure/main.bicep \
  --parameters \
    location="$AZURE_LOCATION" \
    appName="$APP_NAME" \
    environmentName="$ENVIRONMENT_NAME" \
    storageAccountName="$STORAGE_ACCOUNT_NAME" \
    image="$IMAGE" \
    databaseUrl="$DATABASE_URL" \
    appSecretKey="$STAFFLOOP_SECRET_KEY" \
    postgresPassword="$POSTGRES_PASSWORD" \
  --output none

APP_FQDN="$(az deployment group show --resource-group "$AZURE_RESOURCE_GROUP" \
  --name "$DEPLOYMENT_NAME" --query 'properties.outputs.appFqdn.value' -o tsv)"
WAIT_PAGE_URL="$(az deployment group show --resource-group "$AZURE_RESOURCE_GROUP" \
  --name "$DEPLOYMENT_NAME" --query 'properties.outputs.waitPageUrl.value' -o tsv)"

python3 scripts/azure/render_wait_page.py \
  --app-url "https://${APP_FQDN}" \
  --out var/wait/index.html

az storage blob service-properties update --account-name "$STORAGE_ACCOUNT_NAME" \
  --auth-mode login --static-website true \
  --index-document index.html --404-document index.html --only-show-errors >/dev/null
az storage container create --account-name "$STORAGE_ACCOUNT_NAME" \
  --name '$web' --auth-mode login --public-access blob --only-show-errors >/dev/null || true
az storage blob upload --account-name "$STORAGE_ACCOUNT_NAME" \
  --container-name '$web' --name index.html \
  --file var/wait/index.html --auth-mode login --overwrite true --only-show-errors

echo "APP_URL=https://${APP_FQDN}"
echo "WAIT_PAGE_URL=${WAIT_PAGE_URL}"
if [ -n "${GITHUB_ENV:-}" ]; then
  {
    echo "APP_URL=https://${APP_FQDN}"
    echo "WAIT_PAGE_URL=${WAIT_PAGE_URL}"
  } >> "$GITHUB_ENV"
fi
