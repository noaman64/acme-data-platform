# Short names for common commands. Run them as "make test", "make lint" and so on.
# The indented lines must start with a Tab, not spaces.

.PHONY: setup lint test warehouse-setup extract load up down dbt-build tf-plan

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

# Placeholders, filled in by later phases.
up down dbt-build tf-plan:
	@echo "make $@ is not built yet" && exit 1
