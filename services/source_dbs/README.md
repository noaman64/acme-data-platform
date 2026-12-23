# Source databases

The systems a real hotel group would already have, as four databases on one Postgres server. The simulator fills them. The pipelines only read them.

| Database | Stands in for | How the pipelines read it |
|---|---|---|
| `booking` | The online booking platform | Change data capture: every insert, update and delete, from the database's log |
| `pms` | The property management system that the front desk uses | Rows changed since the last read |
| `vendors` | Three outside companies: purchasing, staff rotas and the loyalty app | Never directly, only through the mock APIs |
| `truth` | Nothing real. It says which records are the same person | Only to mark the guest matching |

## How to run

You need Docker. The first start creates the passwords, in `services/source_dbs/.env`, which git ignores.

```bash
make sources-up
```

They listen on `localhost:5433`, and on `source-dbs:5432` for containers on the `acme-shared` Docker network. `make sources-down` stops them and keeps the data.

## Things to know

- **Mistakes are allowed in on purpose**, such as bad emails and unknown codes. The pipelines have to cope with them.
- **The database sets `updated_at` on every update**, so a program that forgets can't hide a change.
- **Each login opens one database**, and can only read it. Only `simulator` can write.
- **The files in `init/` run once**, on the first start. Changing them does not change a server that already has data.
- **An older copy may have an empty `vendors` database.** Fill it with `make simulator-down`, `make simulate-companies`, then `make simulator-up`.
- **The booking log is limited to 2 GB.** If a change data capture reader stops for too long, it loses its place and needs a new full copy, but the disk does not fill up.

## How to test

This starts a temporary copy, checks it and removes it:

```bash
make test-sources
```
