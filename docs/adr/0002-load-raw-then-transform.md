# ADR-0002: Save raw files first, then load, then transform

- **Status:** accepted
- **Date:** 2026-12-22

## Situation

Data has to get from the source systems into the warehouse. It can be changed on the way in, or loaded as it is and changed afterwards.

## Decision

Extract, load, then transform (ELT). Save what each source returns to S3, unchanged, and never edit those files. Load them into raw tables, then use dbt to build everything else.

## Alternatives considered

- **Transform before loading (ETL).** The original data is lost, so fixing a mistake means calling the source again.
- **Load straight into the warehouse without keeping files.** Simpler, and normal for managed connectors, but we could not reload from our own copy.

## Consequences

- The warehouse can be rebuilt from the raw files without calling the sources again. This matters because some sources can't return old data, or limit how often they can be called.
- There is a record of exactly what each source sent.
- Extracting and loading can fail and be retried separately.
- Changing warehouse only means loading the same files again.
- Raw files take up storage and may hold personal data, so they need rules for access and for deleting old copies.
