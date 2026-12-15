#!/usr/bin/env bash
set -euo pipefail

# Best-effort spend guard: delete the demo resource group once actual
# month-to-date cost reaches the budget. Cost data can lag by hours.

AZURE_RESOURCE_GROUP="${AZURE_RESOURCE_GROUP:-rg-staffloop-demo}"
ENFORCE="${ENFORCE:-false}"
LIMIT="${BUDGET_LIMIT_USD:-2}"
SUBSCRIPTION_ID="${AZURE_SUBSCRIPTION_ID:-$(az account show --query id -o tsv)}"
URL="https://management.azure.com/subscriptions/${SUBSCRIPTION_ID}/resourceGroups/${AZURE_RESOURCE_GROUP}/providers/Microsoft.CostManagement/query?api-version=2024-08-01"
BODY='{"type":"ActualCost","timeframe":"MonthToDate","dataset":{"granularity":"None","aggregation":{"totalCost":{"name":"Cost","function":"Sum"}}}}'

COST="$(az rest --method post --url "$URL" --body "$BODY" --query 'properties.rows[0][0]' -o tsv)"
echo "resource group ${AZURE_RESOURCE_GROUP}: actual month-to-date cost=${COST} limit=${LIMIT}"

if python3 - "$COST" "$LIMIT" <<'PY'
import sys
cost = float(sys.argv[1])
limit = float(sys.argv[2])
raise SystemExit(0 if cost >= limit else 1)
PY
then
  if [ "$ENFORCE" = "true" ]; then
    echo "budget limit reached; deleting ${AZURE_RESOURCE_GROUP}"
    az group delete --name "$AZURE_RESOURCE_GROUP" --yes --no-wait
  else
    echo "budget limit reached; ENFORCE is false, not deleting"
  fi
fi
