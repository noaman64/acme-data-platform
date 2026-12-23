#!/usr/bin/env bash
# Prints which GitHub repository this is a copy of, as owner/name.
set -euo pipefail
cd "$(dirname "$0")/.."
address=$(git remote get-url origin)
if [[ ! "$address" =~ github\.com[:/]([^/]+/[^/]+)$ ]]; then
  echo "The remote called origin isn't on GitHub" >&2
  exit 1
fi
echo "${BASH_REMATCH[1]%.git}"
