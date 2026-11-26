#!/usr/bin/env bash
# First full download, ONE CATEGORY AT A TIME: starts the ingestion state machine
# for each category that has not been downloaded yet (no state file in S3) and
# waits for it to finish before the next one. After this, the weekly run only
# fetches products that changed. Safe to run again: done categories are skipped.
#   ./scripts/backfill.sh                 # every missing category
#   ./scripts/backfill.sh en:yogurts      # just one
set -uo pipefail
cd "$(dirname "$0")/../infra"
SM=$(terraform output -raw ingestion_state_machine_arn)
BUCKET=$(terraform output -raw data_bucket)
if [ $# -gt 0 ]; then CATS="$*"; else CATS=$(terraform output -json off_categories | python3 -c 'import json,sys; print(" ".join(json.load(sys.stdin)))'); fi

for CAT in $CATS; do
  KEY="state/ingestion/${CAT//:/_}.json"
  if [ $# -eq 0 ] && aws s3api head-object --bucket "$BUCKET" --key "$KEY" >/dev/null 2>&1; then
    echo "= $CAT already downloaded, skipping"; continue
  fi
  ARN=$(aws stepfunctions start-execution --state-machine-arn "$SM" --input "{\"categories\":[\"$CAT\"],\"skip_recipes\":true,\"notify\":false}" --query executionArn --output text)
  printf "> %-28s" "$CAT"
  while true; do
    S=$(aws stepfunctions describe-execution --execution-arn "$ARN" --query status --output text)
    [ "$S" != "RUNNING" ] && break
    printf "."; sleep 15
  done
  RESULT=$(aws s3api head-object --bucket "$BUCKET" --key "$KEY" >/dev/null 2>&1 && echo "downloaded" || echo "FAILED (will retry next run)")
  echo " $S, $RESULT"
done
echo "Done. The weekly run on Monday sends the usual report email."
