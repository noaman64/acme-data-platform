#!/usr/bin/env bash
# Builds and tests the dbt models that changed since a commit, and whatever depends on them.
# Pull request: DBT_SCHEMA=pr_12 scripts/build_changed_models.sh <commit>
#   builds in analytics_ci, and reads everything else from dev, which saves most of the
#   warehouse's small daily allowance.
# Release: scripts/build_changed_models.sh <commit released last, or nothing> dev|uat|prod
set -euo pipefail
cd "$(dirname "$0")/.."

base="${1:?Usage: $0 <commit> [dev|uat|prod]}"
target="${2:-ci}"
if [[ ! "$target" =~ ^(ci|dev|uat|prod)$ ]]; then
  echo "Unknown environment: $target" >&2
  exit 1
fi
if [ "$target" = ci ]; then
  if [[ ! "${DBT_SCHEMA:-}" =~ ^pr_[0-9]+$ ]]; then
    echo "DBT_SCHEMA must be like pr_12, so that this can't change anybody else's tables" >&2
    exit 1
  fi
  compare_as=dev
  defer=(--defer)
else
  unset DBT_SCHEMA
  compare_as="$target"
  defer=()
fi

uv sync --quiet --locked --directory transform
dbt="$PWD/transform/.venv/bin/dbt"
if [ "$base" = nothing ]; then
  echo "Nothing was released to $target before, so build everything"
  cd transform
  "$dbt" deps --quiet
  exec "$dbt" build --target "$target"
fi

# dbt describes the project as it was before, so it can tell what is different. For a pull
# request that description also says where dev's tables are.
before=$(mktemp -d)
trap 'git worktree remove --force "$before/code" >/dev/null 2>&1 || true; rm -rf "$before"' EXIT
git worktree add --quiet --detach "$before/code" "$base"
(cd "$before/code/transform" && "$dbt" deps --quiet && DBT_SCHEMA=main "$dbt" parse --quiet --target "$compare_as")

cd transform
"$dbt" deps --quiet
state=(--select state:modified+ --state "$before/code/transform/target")
echo "Changed, or depending on a change:"
"$dbt" ls --quiet --target "$target" "${state[@]}" --resource-type model --resource-type snapshot --resource-type seed || true
"$dbt" build --target "$target" "${state[@]}" "${defer[@]}"
