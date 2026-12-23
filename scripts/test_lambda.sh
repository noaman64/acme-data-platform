#!/usr/bin/env bash
# Runs the packed till inbox function in AWS's own Lambda image, with a pretend S3.
set -euo pipefail
cd "$(dirname "$0")/.."

uv run python scripts/build_lambda.py
folder=$(mktemp -d)
trap 'docker rm --force acme-lambda-test acme-lambda-test-aws >/dev/null 2>&1; docker network rm acme-lambda-test >/dev/null 2>&1; rm -rf "$folder"' EXIT
docker rm --force acme-lambda-test acme-lambda-test-aws >/dev/null 2>&1 || true
docker network inspect acme-lambda-test >/dev/null 2>&1 || docker network create acme-lambda-test >/dev/null
python3 -m zipfile -e infra/build/till_inbox.zip "$folder"
chmod -R a+rX "$folder"

# moto pretends to be AWS. The login is made up, so real AWS is never reached.
docker run --detach --name acme-lambda-test-aws --network acme-lambda-test \
  --publish 127.0.0.1:5555:5000 motoserver/moto:5.2.7@sha256:9d6a02f85c40484818cece7a5f54cb27ca4a5eabcfe395c8da1462dcd4997219 >/dev/null
docker run --detach --name acme-lambda-test --network acme-lambda-test \
  --publish 127.0.0.1:9555:8080 --volume "$folder:/var/task:ro" --memory 512m \
  --env AWS_ENDPOINT_URL=http://acme-lambda-test-aws:5000 --env AWS_DEFAULT_REGION=eu-west-2 \
  --env AWS_ACCESS_KEY_ID=testing --env AWS_SECRET_ACCESS_KEY=testing \
  --env ACME_ENV=dev --env CODE_VERSION=test \
  --env ALERTS_TOPIC_ARN=arn:aws:sns:eu-west-2:123456789012:alerts \
  public.ecr.aws/lambda/python:3.12@sha256:ac81fb445707cc12a7779355c6665683dbe1b52df528b67d87965cce11726fc1 acme_ingestion.lambdas.till_inbox.handler >/dev/null

AWS_ENDPOINT_URL=http://127.0.0.1:5555 AWS_DEFAULT_REGION=eu-west-2 \
  AWS_ACCESS_KEY_ID=testing AWS_SECRET_ACCESS_KEY=testing AWS_PROFILE='' \
  uv run python scripts/test_lambda.py || { docker logs acme-lambda-test; exit 1; }
