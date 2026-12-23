# The pretend companies on their own. Build it from the top folder, because it shares code.
FROM ghcr.io/astral-sh/uv:0.14.0 AS uv

FROM python:3.12-slim
COPY --from=uv /uv /bin/uv
WORKDIR /app
# uv checks the whole project against its lock file, so it needs each package's settings.
COPY pyproject.toml uv.lock ./
COPY ingestion/pyproject.toml ingestion/
COPY services/simulator/pyproject.toml services/simulator/
COPY services/reference/pyproject.toml services/reference/
COPY services/mock_apis services/mock_apis
RUN uv sync --locked --no-dev --no-editable --no-cache --package acme-mock-apis
# It only answers web requests, so it doesn't run as an administrator.
USER nobody
CMD ["/app/.venv/bin/acme-mock-apis"]
