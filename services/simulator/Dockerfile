# The simulator on its own. Build it from the top folder, because it shares code.
FROM ghcr.io/astral-sh/uv:0.14.0 AS uv

FROM python:3.12-slim
COPY --from=uv /uv /bin/uv
WORKDIR /app
# uv checks the whole project against its lock file, so it needs each package's settings.
COPY pyproject.toml uv.lock ./
COPY ingestion/pyproject.toml ingestion/
COPY services/mock_apis/pyproject.toml services/mock_apis/
COPY services/reference services/reference
COPY services/simulator services/simulator
RUN uv sync --locked --no-dev --no-editable --no-cache --package acme-simulator
# It only needs to talk to the databases, so it doesn't run as an administrator.
USER nobody
CMD ["/app/.venv/bin/acme-simulate", "live"]
