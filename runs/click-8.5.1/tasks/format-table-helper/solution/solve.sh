#!/bin/bash
# Reference solution: applies the patch to the repository at the base commit.
# Carriage returns are stripped first: a checkout on Windows can give the patch CRLF line
# endings, and Harbor converts only .sh and .py files back when it uploads them.
set -euo pipefail
cd /app
sed 's/\r$//' /solution/solution.patch | git apply --whitespace=nowarn -
