#!/usr/bin/env bash
# Creates the secrets one environment's Airflow needs, encrypted in AWS Parameter Store.
# Run it once per environment, signed in to AWS as yourself. Existing secrets are kept.
# Usage: scripts/create_airflow_secrets.sh dev|uat|prod
set -euo pipefail
cd "$(dirname "$0")/.."

env="${1:-}"
if [[ ! "$env" =~ ^(dev|uat|prod)$ ]]; then
  echo "Usage: $0 dev|uat|prod" >&2
  exit 1
fi

# Use the token from .env unless it is already set.
if [ -z "${MOTHERDUCK_TOKEN:-}" ] && [ -f .env ]; then
  MOTHERDUCK_TOKEN=$(sed -n 's/^MOTHERDUCK_TOKEN=//p' .env)
fi
if [ -z "${MOTHERDUCK_TOKEN:-}" ]; then
  echo "MOTHERDUCK_TOKEN is not set. Add it to .env." >&2
  exit 1
fi
export MOTHERDUCK_TOKEN

# The front desk database's read-only login, made by "make sources-up".
sources=services/source_dbs/.env
if [ ! -f "$sources" ]; then
  echo "$sources does not exist yet. Run make sources-up first." >&2
  exit 1
fi
PMS_READER_PASSWORD=$(sed -n 's/^PMS_READER_PASSWORD=//p' "$sources")
export PMS_READER_PASSWORD
# The pretend companies' logins, made by "make apis-up".
for name in PROCUREMENT_API_KEY WORKFORCE_CLIENT_SECRET LOYALTY_API_KEY; do
  value=$(sed -n "s/^$name=//p" "$sources")
  if [ -z "$value" ]; then
    echo "$name is not in $sources yet. Run make apis-up first." >&2
    exit 1
  fi
  export "$name=$value"
done

# The values go through a private file in memory, because anyone on this
# computer can see the text of a running command.
folder=$(mktemp -d -p /dev/shm)
trap 'rm -rf "$folder"' EXIT

existing=$(aws ssm get-parameters-by-path --path "/acme-dp/$env/airflow" --recursive \
  --query 'Parameters[].Name' --output text)

# Usage: save <name> <Python that makes the value>
save() {
  local name="/acme-dp/$env/airflow/$1"
  if grep -qw -- "$name" <<<"$existing"; then
    echo "kept     $name"
    return
  fi
  NAME="$name" python3 -c "
import base64, json, os, secrets
value = $2
print(json.dumps({'Name': os.environ['NAME'], 'Type': 'SecureString', 'Value': value}))
" >"$folder/secret.json"
  aws ssm put-parameter --cli-input-json "file://$folder/secret.json" >/dev/null
  echo "created  $name"
}

save connections/acme_warehouse "json.dumps({'conn_type': 'generic', 'password': os.environ['MOTHERDUCK_TOKEN']})"
save connections/acme_pms_db "json.dumps({'conn_type': 'postgres', 'host': 'source-dbs', 'port': 5432, 'schema': 'pms', 'login': 'pms_reader', 'password': os.environ['PMS_READER_PASSWORD']})"
save connections/acme_procurement_api "json.dumps({'conn_type': 'http', 'host': 'http://mock-apis:8000', 'password': os.environ['PROCUREMENT_API_KEY']})"
save connections/acme_workforce_api "json.dumps({'conn_type': 'http', 'host': 'http://mock-apis:8000', 'login': 'acme-hotels', 'password': os.environ['WORKFORCE_CLIENT_SECRET']})"
save connections/acme_loyalty_api "json.dumps({'conn_type': 'http', 'host': 'http://mock-apis:8000', 'password': os.environ['LOYALTY_API_KEY']})"
save internal/fernet_key "base64.urlsafe_b64encode(os.urandom(32)).decode()"
save internal/jwt_secret "secrets.token_hex(32)"
save internal/admin_password "secrets.token_urlsafe(18)"
