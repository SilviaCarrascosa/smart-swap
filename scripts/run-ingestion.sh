#!/usr/bin/env bash
# Manually start the weekly ingestion and wait for the result.
set -euo pipefail
cd "$(dirname "$0")/../infra"
SM=$(terraform output -raw ingestion_state_machine_arn)
ARN=$(aws stepfunctions start-execution --state-machine-arn "$SM" --input '{"trigger":"manual"}' --query executionArn --output text)
echo "Execution: $ARN"
while true; do
  STATUS=$(aws stepfunctions describe-execution --execution-arn "$ARN" --query status --output text)
  echo "  $(date +%H:%M:%S) $STATUS"
  [ "$STATUS" != "RUNNING" ] && break
  sleep 20
done
aws stepfunctions describe-execution --execution-arn "$ARN" --query output --output text | python3 -m json.tool || true
