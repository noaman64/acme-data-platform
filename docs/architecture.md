# Architecture

This is the design being built. Most of it does not exist yet.

The platform collects data for a made-up UK hotel group, stores it unchanged, and turns it into tested tables for reporting.

```mermaid
flowchart LR
  subgraph SRC["Sources"]
    BK[("Booking platform: Postgres")]
    PMS[("Property management system: Postgres")]
    EPOS["Till files"]
    API["Mock APIs: procurement, workforce, loyalty"]
    PUB["Public APIs: exchange rates, weather"]
  end

  CDC["Change data capture: Debezium"]
  AF["Airflow: runs the collection code"]
  LAM["Lambda: checks till files"]
  S3[("S3: raw files")]

  subgraph WH["Warehouse"]
    RAW[("Raw tables")] --> STG["Staging"] --> INT["Intermediate"] --> MRT["Marts"]
  end

  BK --> CDC --> S3
  PMS --> AF
  API --> AF
  PUB --> AF
  EPOS --> LAM --> S3
  AF --> S3
  S3 --> RAW
  MRT --> BI["Power BI"]
```

## How data moves

1. **Collect.** Each source's data is saved to S3 exactly as it arrived. These files are never edited.
2. **Load.** Finished batches are copied into raw tables, in a way that is safe to repeat.
3. **Transform.** dbt builds the staging, intermediate and mart tables, and tests them.
4. **Report.** Power BI reads the marts.

Airflow schedules the work and retries failures. Terraform creates the cloud resources. GitHub Actions checks every change.

## Environments

There are three separate environments: **dev** for development, **uat** for a final check before release, and **prod** for live data. They are built from the same code and differ only in settings.

## Releases

The Airflow image is built once for each merge to `main`, and that same image goes to every environment.

```mermaid
flowchart LR
  PR["Pull request: checks"] --> M["Merge to main"] --> IMG["Build the image"] --> DEV["dev"]
  TAG["Version tag, such as v0.1.0"] --> UAT["uat: compare with prod"] --> OK{"Approval"} --> PROD["prod"]
```

A release changes AWS, sets up the warehouse, builds the dbt models that changed, then records the version. GitHub can't reach the computer that runs Airflow, so that computer fetches the recorded version itself, with `make deploy`.

## Decisions

The reasons behind the main choices are in [adr/](adr/).
