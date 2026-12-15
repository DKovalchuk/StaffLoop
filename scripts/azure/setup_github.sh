#!/usr/bin/env bash
set -euo pipefail

# Configure the GitHub environment used by the manual Azure CD workflow.
# Requires: gh auth login, var/azure/azure-demo.env from bootstrap.sh.

IDENTITY_FILE="${IDENTITY_FILE:-var/azure/azure-demo.env}"
if [ ! -f "$IDENTITY_FILE" ]; then
  echo "missing $IDENTITY_FILE; run scripts/azure/bootstrap.sh first" >&2
  exit 1
fi
# shellcheck disable=SC1090
source "$IDENTITY_FILE"

REPO="${GITHUB_REPOSITORY:-DKovalchuk/StaffLoop}"
ENV_NAME="${GITHUB_ENVIRONMENT:-azure-demo}"

gh api --method PUT "repos/${REPO}/environments/${ENV_NAME}" --silent
gh variable set AZURE_CLIENT_ID --env "$ENV_NAME" --repo "$REPO" \
  --body "$AZURE_CLIENT_ID"
gh variable set AZURE_TENANT_ID --env "$ENV_NAME" --repo "$REPO" \
  --body "$AZURE_TENANT_ID"
gh variable set AZURE_SUBSCRIPTION_ID --env "$ENV_NAME" --repo "$REPO" \
  --body "$AZURE_SUBSCRIPTION_ID"
gh variable set AZURE_RESOURCE_GROUP --env "$ENV_NAME" --repo "$REPO" \
  --body "$AZURE_RESOURCE_GROUP"
gh variable set AZURE_LOCATION --env "$ENV_NAME" --repo "$REPO" \
  --body "$AZURE_LOCATION"
gh variable set STORAGE_ACCOUNT_NAME --env "$ENV_NAME" --repo "$REPO" \
  --body "$STORAGE_ACCOUNT_NAME"

if [ -z "${POSTGRES_PASSWORD:-}" ]; then
  POSTGRES_PASSWORD="$(openssl rand -hex 24)"
fi
if [ -z "${STAFFLOOP_SECRET_KEY:-}" ]; then
  STAFFLOOP_SECRET_KEY="$(openssl rand -hex 32)"
fi
gh secret set POSTGRES_PASSWORD --env "$ENV_NAME" --repo "$REPO" \
  --body "$POSTGRES_PASSWORD"
gh secret set STAFFLOOP_SECRET_KEY --env "$ENV_NAME" --repo "$REPO" \
  --body "$STAFFLOOP_SECRET_KEY"

echo "GitHub environment ${ENV_NAME} configured for ${REPO}"
