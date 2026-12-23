# Airflow, our data collection code and the dbt project, in one image.
# Every environment runs this same image; only the settings differ.
FROM apache/airflow:3.4.1-python3.12@sha256:b988b8debfe3aa993395fb5d276547e50c0e4dd38f53ecac457cb38586b8e3e7 AS base

# dbt gets its own Python environment, because its packages clash with Airflow's.
COPY --chown=airflow:root transform /opt/airflow/transform
RUN cd /opt/airflow/transform \
    && UV_PROJECT_ENVIRONMENT=/opt/airflow/dbt_venv uv sync --locked --no-dev --group snowflake --no-cache \
    && export MOTHERDUCK_TOKEN=unused \
    && /opt/airflow/dbt_venv/bin/dbt deps \
    && /opt/airflow/dbt_venv/bin/dbt parse \
    && chmod -R g=u /opt/airflow/transform

# The constraints file lists versions known to work with this Airflow.
# Naming Airflow again stops pip from changing its version.
COPY --chown=airflow:root ingestion /opt/airflow/ingestion
COPY --chown=airflow:root services/reference /opt/airflow/reference
RUN pip install --no-cache-dir \
    --constraint https://raw.githubusercontent.com/apache/airflow/constraints-3.4.1/constraints-3.12.txt \
    apache-airflow==3.4.1 \
    astronomer-cosmos==1.16.1 \
    /opt/airflow/reference \
    '/opt/airflow/ingestion[snowflake]'

COPY --chown=airflow:root orchestration/dags /opt/airflow/dags

# Only built by "make test-dags": the build fails if a pipeline test fails.
FROM base AS test
RUN pip install --no-cache-dir pytest==9.2.0
COPY --chown=airflow:root orchestration/tests /opt/airflow/tests
RUN airflow db migrate && python -m pytest -p no:cacheprovider /opt/airflow/tests

# The image that really runs. It leaves the tests out.
FROM base AS final
ARG CODE_VERSION=unknown
ENV CODE_VERSION=${CODE_VERSION}
# Alerts use this to link to the runbooks.
ARG REPOSITORY_URL=
ENV REPOSITORY_URL=${REPOSITORY_URL}
