# Release a version

Merging to `main` releases to dev by itself. A version tag takes that work to uat, then to prod.

## Steps

1. Check that the `cd` workflow has finished on `main`. It builds the image that uat and prod will use.
2. Choose the version number. For `v1.2.3`: raise the last number for a fix, the middle one for something new, and the first one if a report or a file that others use will stop working.
3. Tag the commit:

   ```bash
   git switch main && git pull
   git tag v0.1.0
   git push origin v0.1.0
   ```

4. Open the `release` run on GitHub. When uat is finished, read the comparison on the run's page. It shows how many rows differ between uat and prod in each table. The changes in this version should explain every difference.
5. Approve prod.
6. Restart Airflow on the new version:

   ```bash
   make deploy ENV=uat
   make deploy ENV=prod
   ```

7. Check that Airflow is healthy, and that the next run of each pipeline works.

The release notes appear on GitHub by themselves, made from the pull requests since the last version.

## Good to know

- Each release replaces uat's raw data with a copy of prod's.
- Guest history can differ between uat and prod, because each one records changes when its own snapshot runs.
- An incremental table keeps its old rows when its model changes. If they need the change too, [rebuild the table](rebuild-incremental-table.md).
- If a release fails part-way, fix the cause and choose "Re-run failed jobs". Every step is safe to repeat.
- On MotherDuck's free plan every environment shares one token, so nothing but the scripts stops one environment's release from changing another's tables.
