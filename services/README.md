# Services

Stand-ins for the source systems: databases, a simulator that fills them with data, mock APIs, and change data capture (recording every insert, update and delete).

## How to run

| Folder | What it is |
|---|---|
| `reference/` | The made-up hotels and suppliers that everything here shares |
| `source_dbs/` | The booking, front desk, vendor and right-answer databases |
| `simulator/` | Acts out the hotels' daily life and fills the source databases |
| `cdc/` | Records every change made on the booking platform |
| `mock_apis/` | Stands in for three outside companies' web services |

Each folder has its own guide.

## How to test

```bash
make test
make test-sources
make test-cdc
```
