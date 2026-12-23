"""One program that pretends to be three companies' web services."""

from collections.abc import Callable
from functools import cache

import uvicorn
from fastapi import FastAPI

from acme_mock_apis import loyalty, procurement, workforce
from acme_mock_apis.data import Data, Database
from acme_mock_apis.trouble import Trouble


def make_app(
    data: Callable[[], Data] | None = None,
    trouble: Trouble | None = None,
    tokens: workforce.Tokens | None = None,
) -> FastAPI:
    data = data or cache(Database)
    app = FastAPI(
        title="Pretend companies", docs_url="/health/docs", openapi_url="/health/api.json"
    )
    app.middleware("http")(trouble or Trouble())
    app.include_router(procurement.make_router(data))
    app.include_router(workforce.make_router(data, tokens or workforce.Tokens()))
    app.include_router(loyalty.make_router(data))

    @app.get("/health")
    def health() -> dict[str, str]:
        data().rows("SELECT 1", {})
        return {"status": "ok"}

    return app


def main() -> None:
    uvicorn.run(make_app(), host="0.0.0.0", port=8000, access_log=False)
