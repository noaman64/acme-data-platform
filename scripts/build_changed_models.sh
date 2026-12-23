#!/usr/bin/env bash
# Builds and tests the dbt models that a pull request changes, and whatever depends on them.
# Everything else is read from dev, which saves most of the warehouse's small daily allowance.
# Usage: DBT_SCHEMA=pr_12 scripts/build_changed_models.sh <commit to compare with>
set -euo pipefail
cd "$(dirname "$0")/.."

base="${1:?Usage: $0 <commit>}"
if [[ ! "${DBT_SCHEMA:-}" =~ ^pr_[0-9]+$ ]]; then
  echo "DBT_SCHEMA must be like pr_12, so that this can't change anybody else's tables" >&2
  exit 1
fi

# dbt describes the project as it was before, so it can tell what is different. Read with
# the dev settings, that description also says where dev's tables are.
before=$(mktemp -d)
trap 'git worktree remove --force "$before/code" >/dev/null 2>&1 || true; rm -rf "$before"' EXIT
git worktree add --quiet --detach "$before/code" "$base"
uv sync --quiet --locked --directory transform
dbt="$PWD/transform/.venv/bin/dbt"
(cd "$before/code/transform" && "$dbt" deps --quiet && DBT_SCHEMA=main "$dbt" parse --quiet --target dev)

cd transform
"$dbt" deps --quiet
state=(--select state:modified+ --state "$before/code/transform/target")
echo "Changed, or depending on a change:"
"$dbt" ls --quiet --target ci "${state[@]}" --resource-type model --resource-type snapshot --resource-type seed || true
"$dbt" build --target ci "${state[@]}" --defer
