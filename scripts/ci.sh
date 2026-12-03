#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
python3 scripts/validate-source.py
python3 scripts/check_provider_snapshot.py
python3 -m unittest discover -s tests -p 'test_workflow_contracts.py'
python3 -m unittest discover -s tests -p 'test_roku_actions_policy_preflight.py'
python3 scripts/validate-terraform.py
python3 -m unittest discover -s tests -p 'test_check_actions_policies.py'
python3 -m unittest discover -s tests -p 'test_apply_actions_policies.py'
bash scripts/test-release-governance.sh
bash scripts/test-public-security.sh
bash scripts/test-control-server-ruleset.sh
tflint --config="$PWD/.tflint.hcl" --recursive
