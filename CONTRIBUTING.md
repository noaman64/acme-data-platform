# Contributing

## Set up

You need Linux (or WSL on Windows), git, make and [uv](https://docs.astral.sh/uv/). Then run:

```bash
make setup
```

## Make a change

1. Create a branch from `main`, for example `feat/exchange-rates`.
2. Make the change, with tests.
3. Run `make lint` and `make test`.
4. Commit. The pre-commit checks run by themselves.
5. Open a pull request. It can be merged once the checks pass.
6. Merging releases it to dev. To take it to uat and prod, follow [Release a version](docs/runbooks/release.md).

## Commit messages

Start with the type of change:

| Type | Use it for |
|---|---|
| `feat:` | Something new |
| `fix:` | A bug fix |
| `docs:` | Documents only |
| `chore:` | Setup and maintenance |
| `ci:` | The GitHub workflows |

## Decisions

Record important design choices in `docs/adr/`, starting from `0000-template.md`.

## Passwords and keys

Never commit them. Copy `.env.example` to `.env`, which git ignores, and put real values there.
