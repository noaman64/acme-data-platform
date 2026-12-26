# Short names for common commands. Run them as "make test", "make lint" and so on.
# The indented lines must start with a Tab, not spaces.

.PHONY: setup lint test warehouse-setup extract load reload pipeline copy-pms dbt-build copy-raw dbt-local dbt-check lint-sql fix-sql dbt-review dbt-docs metrics airflow-image test-dags up down deploy sources-up sources-down test-sources simulate-history simulator-up simulator-down cdc-up cdc-down cdc-status cdc-recopy test-cdc apis-up simulate-companies copy-company copy-weather copy-truth send-till-files test-lambda tf-plan snowflake-migrate dbt-check-snowflake

# How to run dbt, which has its own environment.
DBT = uv run --directory transform

# Get the project ready after downloading it.
setup:
	uv sync --locked
	uv tool install pre-commit
	pre-commit install

# Check the code without running it.
lint:
	uv run ruff check .
	uv run ruff format --check .
	uv run mypy

# Run the tests.
test:
	uv run pytest

# Create the warehouse databases, for example: make warehouse-setup ENV=dev
warehouse-setup:
	./scripts/setup_warehouse.sh $(ENV)

# Collect a source. END is not included, so this collects one day:
# make extract SOURCE=frankfurter ENTITY=rates START=2026-10-01 END=2026-10-02
extract:
	uv run --env-file .env acme-ingest extract --source $(SOURCE) --entity $(ENTITY) --start $(START) --end $(END)

# Load collected data into the warehouse. Takes the same options as extract.
load:
	uv run --env-file .env acme-ingest load --source $(SOURCE) --entity $(ENTITY) --start $(START) --end $(END)

# Load everything S3 still holds for one raw table, without asking the source again:
# make reload SOURCE=pms ENTITY=stays
reload:
	uv run --env-file .env acme-ingest reload --source $(SOURCE) --entity $(ENTITY)

# Collect, load, then build the dbt tables, in the environment named in .env.
# Takes the same options as extract. Stops if a stage fails.
pipeline: extract load
	$(DBT) --env-file ../.env dbt deps
	$(DBT) --env-file ../.env dbt build

.NOTPARALLEL: pipeline

# Copy the front desk database's past into the warehouse, a month at a time:
# make copy-pms START=2024-02-01 END=2026-12-22
copy-pms:
	uv run --env-file .env --env-file services/source_dbs/.env acme-ingest copy-pms --start $(START) --end $(END)

# Copy the simulator's true answers to dev, to see how good the guest matching is.
copy-truth:
	uv run --env-file .env --env-file services/source_dbs/.env acme-ingest copy-truth

# Copy an outside company's past into the warehouse:
# make copy-company SOURCE=workforce START=2024-12-23 END=2026-12-23
copy-company:
	uv run --env-file .env --env-file services/source_dbs/.env acme-ingest copy-company --source $(SOURCE) --start $(START) --end $(END)

# Collect every hotel's past weather: make copy-weather START=2024-12-23 END=2026-12-22
copy-weather:
	uv run --env-file .env acme-ingest copy-weather --start $(START) --end $(END)

# Build and test the dbt tables, for example: make dbt-build ENV=dev
dbt-build:
	$(DBT) --env-file ../.env dbt deps
	$(DBT) --env-file ../.env dbt build --target $(or $(ENV),dev)

# Copy dev's raw tables to this computer, then build and test there as often as you like.
# MotherDuck's free plan only allows a little computing a day. ONLY picks part of the project:
# make dbt-local ONLY=fct_bookings+
LOCAL_COPY = $(CURDIR)/.local
copy-raw:
	uv run --env-file .env python scripts/copy_raw_to_local.py $(LOCAL_COPY)

dbt-local: transform/dbt_packages
	MOTHERDUCK_TOKEN=unused DBT_LOCAL_FOLDER=$(LOCAL_COPY) $(DBT) dbt build --target local $(if $(ONLY),--select $(ONLY))

# Check the style of the SQL. "make fix-sql" puts right what it can.
LOCAL_DBT = mkdir -p /tmp/acme-dbt && MOTHERDUCK_TOKEN=unused DBT_LOCAL_FOLDER=/tmp/acme-dbt
lint-sql: transform/dbt_packages
	$(LOCAL_DBT) $(DBT) sqlfluff lint models snapshots tests

fix-sql: transform/dbt_packages
	$(LOCAL_DBT) $(DBT) sqlfluff fix models snapshots tests

# The style check needs dbt's packages. Download them if they aren't here yet.
transform/dbt_packages:
	MOTHERDUCK_TOKEN=unused $(DBT) dbt deps

# Check the project against dbt's recommended ways of working, without the warehouse.
dbt-review: transform/dbt_packages
	$(LOCAL_DBT) DBT_REVIEW=true $(DBT) dbt build --target local --select package:dbt_project_evaluator dbt_project_evaluator_exceptions

# Make the documentation website, as one file to open in a browser. It uses the local copy.
dbt-docs: transform/dbt_packages
	MOTHERDUCK_TOKEN=unused DBT_LOCAL_FOLDER=$(LOCAL_COPY) $(DBT) dbt docs generate --target local --static
	@echo "Open transform/target/static_index.html in a browser"

# Ask for measures by name: make metrics METRICS=revpar,occupancy_percent BY=metric_time__month
metrics:
	$(DBT) --env-file ../.env mf query --metrics $(METRICS) --group-by $(or $(BY),metric_time__month)

# Check that the dbt project makes sense, without connecting to the warehouse.
dbt-check:
	MOTHERDUCK_TOKEN=unused $(DBT) dbt deps
	MOTHERDUCK_TOKEN=unused $(DBT) dbt parse --warn-error

# The same check for Snowflake. The login is made up, because nothing connects.
dbt-check-snowflake: transform/dbt_packages
	SNOWFLAKE_ACCOUNT=unused SNOWFLAKE_USER=unused SNOWFLAKE_PRIVATE_KEY=unused \
		$(DBT) --group snowflake dbt parse --warn-error --profiles-dir snowflake --target-path target/snowflake

# Make Snowflake's raw tables, for example: make snowflake-migrate ENV=dev
snowflake-migrate:
	ACME_ENV=$(ENV) uv run --env-file .env python -m acme_ingestion.loaders.snowflake_migrations warehouse/snowflake/migrations

# Build the Airflow image, which every environment uses.
airflow-image:
	docker build -f orchestration/Dockerfile --build-arg CODE_VERSION=$$(git describe --always --dirty) \
		--build-arg REPOSITORY_URL=https://github.com/$$(./scripts/repository.sh) \
		-t acme-airflow:local .

# Test the pipeline files inside the image, as they will really run.
test-dags:
	docker build -f orchestration/Dockerfile --target test --progress plain .

# Start or stop the pretend hotel group's databases.
sources-up:
	./scripts/source_dbs.sh up

sources-down:
	./scripts/source_dbs.sh down

# Fill the empty source databases with everything that happened up to now.
simulate-history:
	uv run --env-file services/source_dbs/.env acme-simulate history

# Keep the hotels going in real time, in the background. It catches up after a stop.
simulator-up:
	./scripts/source_dbs.sh simulator-up

simulator-down:
	./scripts/source_dbs.sh simulator-down

# Test the source databases on a temporary copy.
test-sources:
	./scripts/source_dbs.sh test

# Start or stop change data capture, which records every change on the booking platform.
cdc-up:
	./scripts/cdc.sh up

cdc-down:
	./scripts/cdc.sh down

# Show whether it is running and how much it still has to read.
cdc-status:
	./scripts/cdc.sh status

# Copy every table again. Only needed if Debezium was off so long that it lost its place.
cdc-recopy:
	./scripts/cdc.sh recopy

# Test change data capture on a temporary copy.
test-cdc:
	./scripts/cdc.sh test

# Start the three pretend companies' web services.
apis-up:
	./scripts/source_dbs.sh apis-up

# Fill in the pretend companies' past, beside hotels that already have a history.
# Stop the simulator first.
simulate-companies:
	uv run --env-file services/source_dbs/.env acme-simulate companies

# Send an environment every till file so far, then keep sending them, for example:
# make send-till-files ENV=dev
send-till-files:
	./scripts/source_dbs.sh send-till-files $(ENV)

# Test the function that checks till files, in the same image that AWS runs it in.
test-lambda:
	./scripts/test_lambda.sh

# Start or stop Airflow, for example: make up ENV=dev
up:
	./scripts/airflow.sh up $(ENV)

down:
	./scripts/airflow.sh down $(ENV)

# Restart Airflow on the version last released to an environment: make deploy ENV=prod
# VERSION picks another one: make deploy ENV=prod VERSION=v0.1.0
deploy:
	VERSION=$(VERSION) ./scripts/airflow.sh deploy $(ENV)

# Preview what the Terraform code would change in AWS: make tf-plan ENV=dev
# Sign in with "aws login" first. It changes nothing.
tf-plan:
	python3 scripts/build_lambda.py
	terraform -chdir=infra/envs/$(ENV) init -input=false \
		-backend-config="bucket=acme-dp-tfstate-$$(aws sts get-caller-identity --query Account --output text)-eu-west-2"
	TF_VAR_repository_url=https://github.com/$$(./scripts/repository.sh) \
		terraform -chdir=infra/envs/$(ENV) plan -input=false -lock=false
