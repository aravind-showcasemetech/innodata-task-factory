#!/bin/bash
# Verifier: copies in the feature tests, runs them with the repository's existing tests, and writes
# the reward to /logs/verifier/reward.txt (rules in grade.py). Runs offline.
set -u
cd /app
mkdir -p /logs/verifier

# The verifier shares the solver's container because it tests the solver's changes to /app. So
# that a solver cannot weaken the checks, the repository's own test files (and conftest.py) are
# restored to the base commit first, and the feature tests replace any file of the same name.
git checkout -q task-base -- tests/
cp /tests/test_feature_group_command_aliases.py /app/tests/test_feature_group_command_aliases.py

OUTCOMES_PATH=/logs/verifier/outcomes.json PYTHONPATH=/tests \
  python -m pytest -p outcomes --continue-on-collection-errors -q -rA -p no:cacheprovider \
  tests/ > /logs/verifier/pytest.log 2>&1
echo "pytest exit code: $?"
tail -n 5 /logs/verifier/pytest.log

python /tests/grade.py /logs/verifier/outcomes.json /tests/fail_to_pass.json \
  /tests/pass_to_pass.json /logs/verifier
