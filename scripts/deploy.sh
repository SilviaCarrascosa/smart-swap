#!/usr/bin/env bash
# One-command deployment: tests -> terraform apply -> first ingestion run.
set -euo pipefail
cd "$(dirname "$0")/.."
if python3 -c 'import pytest' 2>/dev/null; then python3 -m pytest -q backend/tests; else echo 'pytest not installed: skipping unit tests (CI runs them)'; fi
./scripts/bootstrap-state.sh
cd infra
terraform fmt -recursive >/dev/null
terraform init -backend-config=backend.hcl -input=false
terraform apply -auto-approve -input=false
echo "Infrastructure updated."
echo "First time (or new categories): run ./scripts/backfill.sh to download products one category at a time."
echo
echo "Website:   $(terraform output -raw website_url)"
echo "Dashboard: $(terraform output -raw dashboard_url)"
