# Scripts

Small helper scripts used by the Makefile commands.

## How to run

Run them through `make`, which lists each one. For example, `make copy-raw`. GitHub's workflows run `build_changed_models.sh`, `compare_with_prod.sh` and `drop_pr_schemas.py`.

## How to test

The Lambda script is tested by `make test-lambda`, and the seed script by `make test`.
