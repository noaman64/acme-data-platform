# Old files are still in S3

S3 should delete old files by itself, using lifecycle rules. The `clean_up` pipeline found files past their limit, so a rule is missing, switched off or wrong.

| Folder | Bucket | Limit | What it holds |
|---|---|---|---|
| `quarantine/` | lake | 30 days | Rejected records, which may hold personal details |
| `inbox/` | lake | 30 days | Till files as they arrived |
| `raw/` | lake | 30 days, only in dev | Data as it was collected |
| `athena/` | artifacts | 7 days | Results of queries in Athena, which can hold guests' details |
| `exports/` | artifacts | 30 days | Campaign lists, which hold guests' details in prod |
| `dbt/` | artifacts | 30 days | dbt's record of each step |
| `airflow-logs/` | artifacts | 90 days | The log of each step |

The limits are in `ingestion/src/acme_ingestion/old_files.py`. An alert comes 3 days after a limit, because S3 can take a few days to delete a file.

## Steps

1. Sign in with `aws login`, then see which rules the bucket has:

   ```bash
   bucket=$(aws ssm get-parameter --name /acme-dp/dev/config/artifacts_bucket --query Parameter.Value --output text)
   aws s3api get-bucket-lifecycle-configuration --bucket "$bucket"
   ```

   For the lake, use `lake_bucket` in place of `artifacts_bucket`.
2. Compare them with `infra/modules/data_lake/main.tf`. Add or correct the rule there, in a pull request. Changes made by hand would be undone later.
3. S3 applies a new rule to files that are already there. Look again after two days. The alert should not come back the next Sunday.

Never add a rule for `raw/` in uat or prod. Those files are the only complete copy of what the sources sent.
