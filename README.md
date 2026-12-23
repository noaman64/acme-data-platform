# acme-data-platform

A data platform for a made-up UK hotel group. It collects data from eight sources, stores it unchanged, and turns it into tested tables that answer questions such as "how much profit did each hotel make yesterday?" and "who are our best guests?".

It is a personal project, built the way a company would build it: everything is code, every change is tested, and one build moves from dev to uat to prod. The hotels, guests and sales are invented by a simulator, so nobody's real details are here. The weather and exchange rates are real.

[See every table and where its data comes from](https://noaman64.github.io/acme-data-platform/) in the dbt documentation.

```mermaid
flowchart LR
  BK["Booking platform"] -->|Debezium| S3[("S3: raw files")]
  EPOS["Till files"] -->|Lambda| S3
  API["Front desk, suppliers,<br>rotas, loyalty, weather,<br>exchange rates"] -->|Airflow| S3
  S3 --> RAW["Raw tables"] -->|dbt| MRT["Final tables"] --> BI["Power BI"]
  MRT --> EX["Campaign lists"]
```

## What it does

- **Copies every change on the booking platform**, including deletes, by reading the database's own log.
- **Recognises the same guest in different systems.** Checked against the simulator's true answers, 99.998% of its matches are right, and it finds 99.7% of them.
- **Is safe to run again.** Loading a day twice replaces it, so nothing is counted twice.
- **Notices problems:** rows that make no sense, columns that are new, sources that go quiet and tables that are late. Alerts link to step-by-step guides.
- **Releases with care.** A pull request builds only the dbt models it changes. Prod needs a version tag and an approval.

## Where things are

| Folder | What it holds |
|---|---|
| [ingestion/](ingestion/README.md) | Python that collects data, saves it to S3 and loads it into the warehouse |
| [orchestration/](orchestration/README.md) | Airflow pipelines, and the image they run in |
| [transform/](transform/README.md) | The dbt project |
| [bi/](bi/README.md) | A Power BI report, saved as text |
| [infra/](infra/README.md) | Terraform for AWS |
| [warehouse/](warehouse/README.md) | The first set-up of the warehouse |
| [services/](services/README.md) | The simulator, and stand-ins for the source systems |
| [docs/](docs/README.md) | [Architecture](docs/architecture.md), decisions, standards, runbooks and incident reports |

Good places to start reading: [how booking changes are read](ingestion/src/acme_ingestion/sources/booking_cdc.py), [the release steps](.github/workflows/deploy.yml), and [what happened when things were broken on purpose](docs/incidents/2026-12-23-practice-failures.md).

## Try it

You need Linux (or WSL on Windows), git, make, Docker and [uv](https://docs.astral.sh/uv/). These need no accounts:

```bash
make setup          # get the project ready
make lint test      # check and test the Python code
make test-dags      # build the Airflow image and test the pipelines in it
make test-cdc       # test change data capture on a temporary copy
```

Running all of it needs your own AWS, MotherDuck and GitHub accounts. There is no single command for that yet. The guides in [infra/](infra/README.md), [services/](services/README.md) and [orchestration/](orchestration/README.md) cover their own parts.

## What a company would do differently

- Airflow runs on one laptop, not on a service that is always on.
- MotherDuck's free plan has one login for every environment here, and allows about 20 minutes of computing a day.
- All three environments share one AWS account, kept apart by permissions.
- One person writes, reviews and approves everything.
