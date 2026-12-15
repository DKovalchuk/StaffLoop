#!/usr/bin/env bash
set -euo pipefail

# Best-effort spend guard: delete the demo resource group once actual
# month-to-date cost reaches the budget. Cost data can lag by hours.

AZURE_RESOURCE_GROUP="${AZURE_RESOURCE_GROUP:-rg-staffloop-demo}"
ENFORCE="${ENFORCE:-false}"
LIMIT="${BUDGET_LIMIT_USD:-2}"
BUDGET_NAME="${BUDGET_NAME:-staffloop-demo-monthly}"

COST="$(az consumption budget show --budget-name "$BUDGET_NAME" \
  --resource-group "$AZURE_RESOURCE_GROUP" \
  --query 'currentSpend.amount' -o tsv --only-show-errors 2>/dev/null || true)"
if [ -z "$COST" ]; then
  echo "could not read the budget current spend for ${AZURE_RESOURCE_GROUP}" >&2
  exit 1
fi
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
