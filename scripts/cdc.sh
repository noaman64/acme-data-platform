#!/usr/bin/env bash
# Starts or stops change data capture for the booking platform, shows how it is doing,
# makes a new full copy, or tests everything on a temporary copy.
# Usage: scripts/cdc.sh up|down|status|recopy|test
set -euo pipefail
cd "$(dirname "$0")/../services/cdc"

passwords=../source_dbs/.env
real=(docker compose --project-name acme-cdc --env-file "$passwords")

connect_container=${CONNECT_CONTAINER:-acme-cdc-connect-1}
database_container=${DATABASE_CONTAINER:-acme-sources-source-dbs-1}
connector=http://localhost:8083/connectors/booking

# Talks to Connect from inside its own container, so it needs no open port.
connect_api() {
  docker exec -i "$connect_container" curl --silent --show-error --fail-with-body "$@"
}

# Gives Debezium its settings. Safe to repeat: the same settings change nothing.
register() {
  connect_api -X PUT -H "Content-Type: application/json" --data-binary @- \
    "$connector/config" <booking.json >/dev/null
}

case "${1:-}" in
  up)
    if [ ! -f "$passwords" ] || ! docker network inspect acme-shared >/dev/null 2>&1; then
      echo "Run make sources-up first" >&2
      exit 1
    fi
    "${real[@]}" up --detach --wait
    register
    echo "Change data capture is running. The first start copies every table, which takes a minute or two"
    ;;
  down)
    # Keeps the changes. The database holds on to new ones, up to 2 GB, until this starts again.
    "${real[@]}" down
    ;;
  status)
    connect_api "$connector/status"
    echo
    docker exec "$database_container" psql -U postgres -c "
      SELECT slot_name, active, wal_status,
        pg_size_pretty(pg_current_wal_lsn() - confirmed_flush_lsn) AS waiting_to_be_read
      FROM pg_replication_slots"
    ;;
  recopy)
    # For when the database no longer holds the changes that Debezium needs next.
    connect_api -X PUT "$connector/stop"
    for _ in $(seq 30); do
      connect_api "$connector/status" | grep -q '"tasks":\[\]' && break
      sleep 1
    done
    docker exec "$database_container" psql -U postgres -qAtc "
      SELECT pg_drop_replication_slot(slot_name)
      FROM pg_replication_slots WHERE slot_name = 'booking_cdc'"
    connect_api -X DELETE "$connector/offsets"
    echo
    connect_api -X PUT "$connector/resume"
    echo "Making a new full copy. The old changes are kept"
    ;;
  test)
    # Separate copies with their own passwords, ports and network, removed afterwards.
    folder=$(mktemp -d)
    (
      umask 077
      for name in ADMIN SIMULATOR BOOKING_READER BOOKING_CDC PMS_READER VENDORS_READER TRUTH_READER; do
        echo "${name}_PASSWORD=$(python3 -c 'import secrets; print(secrets.token_hex(24))')"
      done >"$folder/env"
    )
    export SOURCE_DBS_PORT=5440 KAFKA_PORT=19093 SHARED_NETWORK=acme-cdc-test
    export CONNECT_CONTAINER=acme-cdc-test-connect-1 DATABASE_CONTAINER=acme-cdc-test-dbs-source-dbs-1
    databases=(docker compose --project-name acme-cdc-test-dbs --env-file "$folder/env" --file ../source_dbs/docker-compose.yaml)
    copy=(docker compose --project-name acme-cdc-test --env-file "$folder/env")
    remove_copies() {
      "${copy[@]}" down --volumes >/dev/null 2>&1 || true
      "${databases[@]}" down --volumes >/dev/null 2>&1 || true
      docker network rm "$SHARED_NETWORK" >/dev/null 2>&1 || true
    }
    trap 'remove_copies; rm -rf "$folder"' EXIT
    # In case an earlier test was interrupted. Its passwords would not match these.
    remove_copies
    docker network inspect "$SHARED_NETWORK" >/dev/null 2>&1 || docker network create "$SHARED_NETWORK" >/dev/null
    "${databases[@]}" up --detach --wait &
    "${copy[@]}" up --detach --wait || { "${copy[@]}" logs | tail -60; exit 1; }
    wait $! || { "${databases[@]}" logs | tail -40; exit 1; }
    set -a
    # shellcheck source=/dev/null
    . "$folder/env"
    set +a
    (cd ../.. && uv run pytest services/cdc/tests) || { "${copy[@]}" logs connect | tail -60; exit 1; }
    ;;
  *)
    echo "Usage: $0 up|down|status|recopy|test" >&2
    exit 1
    ;;
esac
