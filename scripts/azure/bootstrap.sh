#!/usr/bin/env bash
set -euo pipefail

# One-time Azure bootstrap for the time-boxed StaffLoop demo.
# Creates the resource group, GitHub OIDC identity, roles and the $2 budget.

AZURE_RESOURCE_GROUP="${AZURE_RESOURCE_GROUP:-rg-staffloop-demo}"
AZURE_LOCATION="${AZURE_LOCATION:-eastus}"
STORAGE_ACCOUNT_NAME="${STORAGE_ACCOUNT_NAME:-ststaffloopdemo}"
APP_DISPLAY_NAME="${APP_DISPLAY_NAME:-staffloop-github-azure-demo}"
GITHUB_REPOSITORY="${GITHUB_REPOSITORY:-DKovalchuk/StaffLoop}"
GITHUB_ENVIRONMENT="${GITHUB_ENVIRONMENT:-azure-demo}"
if [ -z "${GITHUB_SUBJECT:-}" ] && command -v gh >/dev/null 2>&1; then
  REPO_JSON="$(gh api "repos/${GITHUB_REPOSITORY}" 2>/dev/null || true)"
  OWNER="$(printf '%s' "$REPO_JSON" | python3 -c 'import json,sys; print(json.load(sys.stdin)["owner"]["login"])' 2>/dev/null || true)"
  OWNER_ID="$(printf '%s' "$REPO_JSON" | python3 -c 'import json,sys; print(json.load(sys.stdin)["owner"]["id"])' 2>/dev/null || true)"
  REPO_NAME="$(printf '%s' "$REPO_JSON" | python3 -c 'import json,sys; print(json.load(sys.stdin)["name"])' 2>/dev/null || true)"
  REPO_ID="$(printf '%s' "$REPO_JSON" | python3 -c 'import json,sys; print(json.load(sys.stdin)["id"])' 2>/dev/null || true)"
  if [ -n "$OWNER_ID" ] && [ -n "$REPO_ID" ]; then
    GITHUB_SUBJECT="repo:${OWNER}@${OWNER_ID}/${REPO_NAME}@${REPO_ID}:environment:${GITHUB_ENVIRONMENT}"
  fi
fi
GITHUB_SUBJECT="${GITHUB_SUBJECT:-repo:DKovalchuk/StaffLoop:environment:azure-demo}"
FEDERATED_NAME="${FEDERATED_NAME:-github-azure-demo}"
NOTIFICATION_EMAIL="${NOTIFICATION_EMAIL:?set NOTIFICATION_EMAIL for budget alerts}"
BUDGET_NAME="${BUDGET_NAME:-staffloop-demo-monthly}"
BUDGET_AMOUNT="${BUDGET_AMOUNT:-2}"

for provider in Microsoft.App Microsoft.Storage Microsoft.Consumption Microsoft.Insights; do
  state="$(az provider show -n "$provider" --query registrationState -o tsv 2>/dev/null || true)"
  if [ "$state" != "Registered" ]; then
    echo "Registering $provider"
    az provider register -n "$provider" --wait
  fi
done

az group create --name "$AZURE_RESOURCE_GROUP" --location "$AZURE_LOCATION" --output none
RESOURCE_GROUP_ID="$(az group show --name "$AZURE_RESOURCE_GROUP" --query id -o tsv)"
SUBSCRIPTION_ID="$(az account show --query id -o tsv)"
TENANT_ID="$(az account show --query tenantId -o tsv)"

APP_ID="$(az ad app list --display-name "$APP_DISPLAY_NAME" --query '[0].appId' -o tsv)"
if [ -z "$APP_ID" ] || [ "$APP_ID" = "null" ]; then
  APP_ID="$(az ad app create --display-name "$APP_DISPLAY_NAME" --query appId -o tsv)"
fi

SP_OBJECT_ID="$(az ad sp show --id "$APP_ID" --query id -o tsv 2>/dev/null || true)"
if [ -z "$SP_OBJECT_ID" ] || [ "$SP_OBJECT_ID" = "null" ]; then
  SP_OBJECT_ID="$(az ad sp create --id "$APP_ID" --query id -o tsv)"
fi

EXISTING_CREDENTIAL="$(az ad app federated-credential list --id "$APP_ID" \
  --query "[?name=='$FEDERATED_NAME'].name" -o tsv 2>/dev/null || true)"
if [ -z "$EXISTING_CREDENTIAL" ]; then
  az ad app federated-credential create --id "$APP_ID" --parameters "{
    \"name\": \"$FEDERATED_NAME\",
    \"issuer\": \"https://token.actions.githubusercontent.com\",
    \"subject\": \"$GITHUB_SUBJECT\",
    \"audiences\": [\"api://AzureADTokenExchange\"]
  }" --output none
fi

assign_role() {
  local role="$1"
  local principal_id="$2"
  local principal_type="$3"
  local existing
  existing="$(az role assignment list --assignee "$principal_id" --role "$role" \
    --scope "$RESOURCE_GROUP_ID" --query '[].id' -o tsv)"
  if [ -z "$existing" ]; then
    az role assignment create --assignee-object-id "$principal_id" \
      --assignee-principal-type "$principal_type" --role "$role" \
      --scope "$RESOURCE_GROUP_ID" --output none
  fi
}

assign_role "Contributor" "$SP_OBJECT_ID" "ServicePrincipal"
assign_role "Storage Blob Data Contributor" "$SP_OBJECT_ID" "ServicePrincipal"
assign_role "Cost Management Reader" "$SP_OBJECT_ID" "ServicePrincipal"

USER_OBJECT_ID="$(az ad signed-in-user show --query id -o tsv)"
assign_role "Storage Blob Data Contributor" "$USER_OBJECT_ID" "User"

START_DATE="$(date -u +%Y-%m-01T00:00:00Z)"
END_DATE="$(date -u -d "$(date -u +%Y-%m-01) +1 year" +%Y-%m-%dT00:00:00Z)"
BUDGET_URL="https://management.azure.com/subscriptions/${SUBSCRIPTION_ID}/resourceGroups/${AZURE_RESOURCE_GROUP}/providers/Microsoft.Consumption/budgets/${BUDGET_NAME}?api-version=2023-05-01"
BUDGET_BODY="$(cat <<JSON
{
  "properties": {
    "category": "Cost",
    "amount": ${BUDGET_AMOUNT},
    "timeGrain": "Monthly",
    "timePeriod": {
      "startDate": "${START_DATE}",
      "endDate": "${END_DATE}"
    },
    "notifications": {
      "Actual_50": {
        "enabled": true,
        "operator": "GreaterThanOrEqualTo",
        "threshold": 50,
        "thresholdType": "Actual",
        "contactEmails": ["${NOTIFICATION_EMAIL}"]
      },
      "Actual_80": {
        "enabled": true,
        "operator": "GreaterThanOrEqualTo",
        "threshold": 80,
        "thresholdType": "Actual",
        "contactEmails": ["${NOTIFICATION_EMAIL}"]
      },
      "Actual_100": {
        "enabled": true,
        "operator": "GreaterThanOrEqualTo",
        "threshold": 100,
        "thresholdType": "Actual",
        "contactEmails": ["${NOTIFICATION_EMAIL}"]
      },
      "Forecast_100": {
        "enabled": true,
        "operator": "GreaterThanOrEqualTo",
        "threshold": 100,
        "thresholdType": "Forecasted",
        "contactEmails": ["${NOTIFICATION_EMAIL}"]
      }
    }
  }
}
JSON
)"
az rest --method put --url "$BUDGET_URL" --body "$BUDGET_BODY" --output none

mkdir -p var/azure
cat > var/azure/azure-demo.env <<ENV
AZURE_CLIENT_ID=${APP_ID}
AZURE_TENANT_ID=${TENANT_ID}
AZURE_SUBSCRIPTION_ID=${SUBSCRIPTION_ID}
AZURE_RESOURCE_GROUP=${AZURE_RESOURCE_GROUP}
AZURE_LOCATION=${AZURE_LOCATION}
STORAGE_ACCOUNT_NAME=${STORAGE_ACCOUNT_NAME}
ENV
chmod 600 var/azure/azure-demo.env

echo "Azure bootstrap ready:"
echo "  resource group: $AZURE_RESOURCE_GROUP ($AZURE_LOCATION)"
echo "  client id: $APP_ID"
echo "  tenant id: $TENANT_ID"
echo "  subscription: $SUBSCRIPTION_ID"
echo "  budget: $BUDGET_NAME = \$${BUDGET_AMOUNT}/month"
echo "  local identity file: var/azure/azure-demo.env"
