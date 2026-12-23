#!/usr/bin/env bash
# Starts or stops the pretend hotel group's databases, or tests them on a temporary copy.
# Usage: scripts/source_dbs.sh up|down|simulator-up|simulator-down|apis-up|send-till-files|test
set -euo pipefail
cd "$(dirname "$0")/../services/source_dbs"
# Lets the simulator read the AWS login that sends the till files.
SIMULATOR_UID=$(id -u)
export SIMULATOR_UID

# Usage: write_passwords <file>
# Adds any password that is missing, and keeps the ones already there.
write_passwords() {
  local name
  # Only you can read the file. Git ignores it.
  (
    umask 077
    touch "$1"
    for name in {ADMIN,SIMULATOR,BOOKING_READER,BOOKING_CDC,PMS_READER,VENDORS_READER,TRUTH_READER}_PASSWORD \
      PROCUREMENT_API_KEY WORKFORCE_CLIENT_SECRET LOYALTY_API_KEY; do
      grep -q "^$name=" "$1" ||
        echo "$name=$(python3 -c 'import secrets; print(secrets.token_hex(24))')" >>"$1"
    done
  )
}

make_network() {
  docker network inspect "$1" >/dev/null 2>&1 || docker network create "$1" >/dev/null
}

case "${1:-}" in
  up)
    write_passwords .env
    make_network acme-shared
    docker compose --project-name acme-sources --env-file .env up --detach --wait
    echo "The source databases are ready on localhost:5433"
    ;;
  down)
    # Keeps the data. Stops the simulator too, because it needs the databases.
    docker compose --project-name acme-sources --env-file .env --profile simulator --profile apis down
    ;;
  simulator-up)
    # It first works through the past, which takes about a minute.
    docker compose --project-name acme-sources --env-file .env up --detach --build --wait simulator
    echo "The simulator is running. It will also start again whenever Docker does"
    ;;
  send-till-files)
    if [[ ! "${2:-}" =~ ^(dev|uat|prod)$ ]]; then
      echo "Usage: $0 send-till-files dev|uat|prod" >&2
      exit 1
    fi
    # The running simulator looks for new environments only when it starts.
    docker compose --project-name acme-sources --env-file .env build simulator
    docker compose --project-name acme-sources --env-file .env run --rm --no-deps \
      simulator /app/.venv/bin/acme-simulate till-files --env "$2"
    docker compose --project-name acme-sources --env-file .env up --detach --wait simulator
    ;;
  apis-up)
    write_passwords .env
    docker compose --project-name acme-sources --env-file .env up --detach --build --wait mock-apis
    echo "The pretend companies are ready on http://localhost:8090"
    ;;
  simulator-down)
    docker compose --project-name acme-sources --env-file .env rm --stop --force simulator
    ;;
  test)
    # A separate copy with its own passwords, port and network, removed afterwards.
    folder=$(mktemp -d)
    write_passwords "$folder/env"
    export SOURCE_DBS_PORT=5439 SHARED_NETWORK=acme-sources-test
    copy=(docker compose --project-name acme-sources-test --env-file "$folder/env")
    trap '"${copy[@]}" down --volumes >/dev/null 2>&1; docker network rm "$SHARED_NETWORK" >/dev/null 2>&1; rm -rf "$folder"' EXIT
    make_network "$SHARED_NETWORK"
    "${copy[@]}" up --detach --wait || { "${copy[@]}" logs | tail -40; exit 1; }
    set -a
    # shellcheck source=/dev/null
    . "$folder/env"
    set +a
    (cd ../.. && uv run pytest services/source_dbs/tests)
    ;;
  *)
    echo "Usage: $0 up|down|simulator-up|simulator-down|apis-up|send-till-files|test" >&2
    exit 1
    ;;
esac
