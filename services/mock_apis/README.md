# Mock APIs

Pretend web services from three outside companies. Each works differently, because real ones do. They only read the `vendors` database, which the simulator fills.

| Company | How you sign in | How you read page by page | Only what changed? |
|---|---|---|---|
| `/procurement/api` (purchasing) | A key in `X-Api-Key` | `id[gt]=` the last ID you have, 50 at a time | Yes, with `updated-at[gt_or_eq]` and `updated-at[lt]` |
| `/workforce/v1` (staff rotas) | Swap an ID and secret for a token that lasts 10 minutes | Each page gives the `nextCursor` | Yes, with `updatedSince` and `updatedBefore` |
| `/loyalty` (the loyalty app) | `Authorization: Api-Key ...` | Page numbers | No, you have to read everything |

Purchasing copies the style of Coupa, a real purchasing system.

## They go wrong on purpose

- About 2 in 100 requests fail with a 503 error, and 1 in 100 is slow.
- More than 100 requests to one company in 10 seconds gets a 429, which says how long to wait.
- The loyalty app really deletes members who ask, so page numbers can shift while you read.

## How to run

You need the source databases and a history (see `services/source_dbs/`).

```bash
make apis-up
```

They answer on `http://localhost:8090`, and on `http://mock-apis:8000` for containers. `http://localhost:8090/health/docs` lists every address. The keys are in `services/source_dbs/.env`, which git ignores.

## How to test

```bash
uv run pytest services/mock_apis
make test-sources
```

The second also checks them against a real database.
