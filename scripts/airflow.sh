#!/usr/bin/env bash
# Starts or stops one environment's copy of Airflow.
# Usage: scripts/airflow.sh up|down|deploy dev|uat|prod
# "up" runs the image made on this computer. "deploy" runs the version last released to that
# environment, or the one named in VERSION.
set -euo pipefail
cd "$(dirname "$0")/../orchestration"

action="${1:-}"
env="${2:-}"
if [[ ! "$action" =~ ^(up|down|deploy)$ ]] || [[ ! "$env" =~ ^(dev|uat|prod)$ ]]; then
  echo "Usage: $0 up|down|deploy dev|uat|prod" >&2
  exit 1
fi
if [ ! -f "envs/$env.env" ]; then
  echo "envs/$env.env does not exist yet" >&2
  exit 1
fi

# Read this environment's settings and secrets as its own Airflow role, only into memory.
setting() {
  AWS_CONFIG_FILE=~/.aws-acme-airflow/config \
    AWS_SHARED_CREDENTIALS_FILE=~/.aws-acme-airflow/credentials \
    aws ssm get-parameter --profile "acme-$env" --with-decryption \
    --name "/acme-dp/$env/$1" --query Parameter.Value --output text
}
secret() { setting "airflow/internal/$1"; }
# Where Airflow keeps its logs. Not a secret, but the name differs in each environment.
ARTIFACTS_BUCKET=$(setting config/artifacts_bucket)
export ARTIFACTS_BUCKET
if [ "$action" = deploy ]; then
  version="${VERSION:-$(setting config/image_tag)}"
  repository=$(../scripts/repository.sh)
  owner=${repository%%/*}
  # Image names can't hold capital letters.
  export AIRFLOW_IMAGE="ghcr.io/${owner,,}/acme-airflow:$version"
  docker pull --quiet "$AIRFLOW_IMAGE"
fi
AIRFLOW_FERNET_KEY=$(secret fernet_key)
AIRFLOW_JWT_SECRET=$(secret jwt_secret)
AIRFLOW_ADMIN_PASSWORD=$(secret admin_password)
AIRFLOW_UID=$(id -u)
export AIRFLOW_FERNET_KEY AIRFLOW_JWT_SECRET AIRFLOW_ADMIN_PASSWORD AIRFLOW_UID

compose=(docker compose --project-name "acme-$env" --env-file "envs/$env.env" --file docker-compose.yaml)
# Reads the files on this computer instead of the ones in the image, so not for a release.
if [ "$env" = dev ] && [ "$action" != deploy ]; then
  compose+=(--file docker-compose.dev.yaml)
fi
if [ "$action" != down ]; then
  # Lets tasks reach the source databases.
  docker network inspect acme-shared >/dev/null 2>&1 || docker network create acme-shared >/dev/null
  "${compose[@]}" up --detach
  echo "Airflow is starting. $("${compose[@]}" config --format json |
    python3 -c 'import json,sys; print("Open http://localhost:" + json.load(sys.stdin)["services"]["api-server"]["ports"][0]["published"])')"
else
  # Keeps the database and logs, so nothing is lost.
  "${compose[@]}" down
fi
