#!/bin/bash
# Reference solution: applies the patch to the repository at the base commit.
set -euo pipefail
cd /app
git apply --whitespace=nowarn /solution/solution.patch
