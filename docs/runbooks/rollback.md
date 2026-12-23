# Go back to an earlier version

Use this when a release to prod broke something and a fix will take a while. The examples go back to `v0.1.0`.

## Steps

1. Restart Airflow on the earlier version. This stops the new code straight away:

   ```bash
   make deploy ENV=prod VERSION=v0.1.0
   ```

2. Put AWS and the dbt tables back too. This goes straight to prod, and only accepts versions that have been there before:

   ```bash
   gh workflow run release.yml --ref v0.1.0
   ```

3. Approve prod on the run's page. It rebuilds the models that differ between the two versions, then records `v0.1.0` as the released version.
4. Check that the next pipeline runs work, and that the wrong numbers are right again.
5. Fix the problem on `main`, and release the fix as a new version. Never move or reuse a tag.

## What this doesn't undo

- **Raw data and S3 files.** They stay as they are. If they are wrong, [load the raw files again](reload-raw-files.md).
- **Old rows in incremental tables.** [Rebuild the table](rebuild-incremental-table.md) if the bad version changed them.
- **Tables that only the newer version had.** They stay, but nothing updates them, so `check_freshness_targets` no longer checks them either.
- **Airflow's own database.** An earlier version of our code is fine. An earlier version of Airflow itself is not: it can't read a database that a newer one has upgraded.
