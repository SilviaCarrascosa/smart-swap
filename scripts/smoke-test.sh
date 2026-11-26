#!/usr/bin/env bash
# Security smoke test: the API must reject calls without a valid Cognito token.
set -uo pipefail
cd "$(dirname "$0")/../infra"
API=$(terraform output -raw api_url)
check() { # method path expected
  local args=(-s -o /dev/null -w "%{http_code}" -X "$1" "$API$2" -H "content-type: application/json")
  [ -n "${4:-}" ] && args+=(-H "Authorization: $4")
  [ "$1" != "GET" ] && args+=(-d '{}')
  code=$(curl "${args[@]}")
  if [ "$code" = "$3" ]; then echo "PASS $1 $2 -> $code"; else echo "FAIL $1 $2 -> $code (expected $3)"; FAILED=1; fi
}
FAILED=0
check GET  /health  200
check POST /swap    401
check GET  /profile 401
check POST /ratings 401
check POST /swap    401 "Bearer forged.token.value"
exit $FAILED
