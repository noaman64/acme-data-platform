"""Ways to sign in to a web service."""

from collections.abc import Generator

import httpx


class KeyInHeader(httpx.Auth):
    def __init__(self, header: str, value: str) -> None:
        self._header = header
        self._value = value

    def auth_flow(self, request: httpx.Request) -> Generator[httpx.Request, httpx.Response, None]:
        request.headers[self._header] = self._value
        yield request


class ClientCredentials(httpx.Auth):
    """Swaps an ID and secret for a token, and gets a new one when it runs out (OAuth 2)."""

    requires_response_body = True

    def __init__(self, token_url: str, client_id: str, client_secret: str) -> None:
        self._token_url = token_url
        self._client_id = client_id
        self._client_secret = client_secret
        self._token: str | None = None

    def auth_flow(self, request: httpx.Request) -> Generator[httpx.Request, httpx.Response, None]:
        fresh = self._token is None
        if fresh:
            self._read_token((yield self._token_request(request.url)))
        request.headers["Authorization"] = f"Bearer {self._token}"
        response = yield request
        if response.status_code == 401 and not fresh:
            self._token = None
            self._read_token((yield self._token_request(request.url)))
            request.headers["Authorization"] = f"Bearer {self._token}"
            yield request

    def _token_request(self, near: httpx.URL) -> httpx.Request:
        return httpx.Request(
            "POST",
            near.join(self._token_url),
            data={
                "grant_type": "client_credentials",
                "client_id": self._client_id,
                "client_secret": self._client_secret,
            },
        )

    def _read_token(self, response: httpx.Response) -> None:
        if response.status_code == 429 or response.status_code >= 500:
            # WebClient waits and tries again after this kind of error.
            raise httpx.TransportError(f"Sign-in returned {response.status_code}")
        response.raise_for_status()
        self._token = response.json()["access_token"]
