"""HTTP client for the RedCheck API, with errors turned into messages an agent can act on."""

from __future__ import annotations

from typing import Any

import httpx

UNAVAILABLE = "RedCheck is unavailable right now. Try again in a moment."
NOT_AUTHENTICATED = "Not authenticated with RedCheck: the token is missing or has expired."
FALLBACK_DETAILS = {
    400: "The request was not valid.",
    403: "You are not allowed to do this.",
    404: "Not found.",
    405: "This action is not supported.",
    409: "This conflicts with the current state.",
}


class RedCheckError(Exception):
    """A failed call to the API. The message is safe to show to the agent and the user."""

    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


class RedCheckAPI:
    def __init__(self, base_url: str, token: str | None, *, transport: httpx.AsyncBaseTransport | None = None,
                 timeout: float = 20.0):
        headers = {"Accept": "application/json"}
        if token:
            headers["Authorization"] = f"Bearer {token}"
        self._client = httpx.AsyncClient(base_url=base_url, headers=headers, transport=transport, timeout=timeout)

    async def aclose(self) -> None:
        await self._client.aclose()

    async def request(self, method: str, path: str, *, params: dict[str, Any] | None = None,
                      json: Any = None) -> Any:
        query = {key: value for key, value in (params or {}).items() if value is not None}
        try:
            response = await self._client.request(method, path, params=query or None, json=json)
        except httpx.HTTPError:
            raise RedCheckError(UNAVAILABLE) from None
        if response.status_code >= 400:
            raise error_from(response)
        return body_of(response)

    async def get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        return await self.request("GET", path, params=params)

    async def post(self, path: str, json: Any = None, params: dict[str, Any] | None = None) -> Any:
        return await self.request("POST", path, json=json, params=params)

    async def put(self, path: str, json: Any) -> Any:
        return await self.request("PUT", path, json=json)

    async def patch(self, path: str, json: Any = None) -> Any:
        return await self.request("PATCH", path, json=json)

    async def delete(self, path: str) -> Any:
        return await self.request("DELETE", path)


def body_of(response: httpx.Response) -> Any:
    """JSON when the body is JSON (some endpoints send JSON as text/plain), text otherwise, None when empty."""
    if response.status_code == 204 or not response.content:
        return None
    try:
        return response.json()
    except ValueError:
        return response.text


def error_from(response: httpx.Response) -> RedCheckError:
    status = response.status_code
    if status == 401:
        return RedCheckError(NOT_AUTHENTICATED, status)
    if status >= 500:
        # Never pass a server error's body on: it may hold internal details.
        return RedCheckError(UNAVAILABLE, status)
    detail = None
    field_errors: list[dict[str, Any]] = []
    try:
        data = response.json()
    except ValueError:
        data = None
    if isinstance(data, dict):
        # RFC 9457 ProblemDetail, from the backend's global error handler.
        detail = data.get("detail") or data.get("error")
        field_errors = [e for e in data.get("fieldErrors") or [] if isinstance(e, dict)]
    elif data is None:
        text = response.text.strip()
        if text and len(text) <= 300 and not text.startswith("<"):
            detail = text  # a few controllers answer with a plain sentence
    detail = detail or FALLBACK_DETAILS.get(status, f"The request failed (HTTP {status}).")
    if field_errors:
        detail += " " + "; ".join(f"{e.get('field')}: {e.get('message')}" for e in field_errors)
    return RedCheckError(detail, status)
