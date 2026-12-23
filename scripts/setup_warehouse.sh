#!/usr/bin/env bash
# Creates the MotherDuck databases for one environment.
# Usage: scripts/setup_warehouse.sh dev|uat|prod|ci
# "uat-raw-from-prod" replaces uat's raw data with a copy of prod's.
set -euo pipefail
cd "$(dirname "$0")/.."

env="${1:-}"
case "$env" in
  dev | uat | prod) sql=$(sed "s/__ENV__/$env/g" warehouse/bootstrap/environment.sql) ;;
  ci) sql=$(cat warehouse/bootstrap/ci.sql) ;;
  uat-raw-from-prod) sql=$(cat warehouse/bootstrap/uat_raw_from_prod.sql) ;;
  *)
    echo "Usage: $0 dev|uat|prod|ci|uat-raw-from-prod" >&2
    exit 1
    ;;
esac

# Use the token from .env unless it is already set.
if [ -z "${MOTHERDUCK_TOKEN:-}" ] && [ -f .env ]; then
  MOTHERDUCK_TOKEN=$(sed -n 's/^MOTHERDUCK_TOKEN=//p' .env)
fi
if [ -z "${MOTHERDUCK_TOKEN:-}" ]; then
  echo "MOTHERDUCK_TOKEN is not set. Add it to .env." >&2
  exit 1
fi
export MOTHERDUCK_TOKEN

uv run --locked python -c 'import sys, duckdb; duckdb.connect("md:").execute(sys.argv[1])' "$sql"
echo "$env is ready"
