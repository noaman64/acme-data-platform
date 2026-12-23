#!/usr/bin/env bash
# Prints how uat's final tables differ from prod's, as a table for the release's page on GitHub.
# It only reports. The person who approves the release decides if the differences are right.
set -euo pipefail
cd "$(dirname "$0")/../transform"

uv run --locked dbt --quiet run-operation compare_tables_with --target uat --args '{database: analytics_prod}'
