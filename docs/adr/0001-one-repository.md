# ADR-0001: One repository for everything

- **Status:** accepted
- **Date:** 2026-12-22

## Situation

The platform has several parts: infrastructure, data collection, scheduling, dbt models and simulated source systems. They could live in one repository (a monorepo) or in several.

## Decision

Keep everything in one repository, with a top-level folder for each part.

## Alternatives considered

- **One repository per part.** Each part could be released separately, but adding one data source would need matching changes in several places, merged in the right order.

## Consequences

- Adding a source is one pull request covering the extractor, the pipeline, the dbt models and the infrastructure.
- All parts share the same tools, checks and version history.
- As the project grows, the automated checks will need to work out which folders changed, so they don't run everything every time.
- A `CODEOWNERS` file is needed to say who reviews which folders.
