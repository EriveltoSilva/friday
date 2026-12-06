"""What every connector shares: one HTTP client (tests replace `transport`), the shape of
what is read (Doc) and of one page of reading (Page), and the errors said to the user.
"""

import datetime as dt
import hashlib
import json
from dataclasses import dataclass, field

import httpx

TIMEOUT = 30.0
transport: httpx.AsyncBaseTransport | None = None  # tests: httpx.MockTransport(...)


class ConnectorError(Exception):
    """Said to the user as it is ("liga de novo a conta Google")."""


class Reconnect(ConnectorError):
    """The service no longer accepts the credentials: the user connects again."""


def client(**kw) -> httpx.AsyncClient:
    return httpx.AsyncClient(timeout=TIMEOUT, transport=transport, **kw)


@dataclass
class Doc:
    """One thing read, already in our shape (tbl_connector_items)."""

    ref: str
    kind: str
    title: str = ""
    body: str = ""
    who: str = ""
    people: list[str] = field(default_factory=list)
    at: dt.datetime | None = None
    ends_at: dt.datetime | None = None
    url: str = ""
    meta: dict = field(default_factory=dict)
    important: bool = False
    done: bool = False
    deleted: bool = False  # gone in the service: removed here too

    def sha(self) -> str:
        data = [self.title, self.body, self.who, self.people, str(self.at), str(self.ends_at),
                self.url, self.meta, self.important, self.done]  # fmt: skip
        return hashlib.sha256(json.dumps(data, sort_keys=True, default=str).encode()).hexdigest()


@dataclass
class Page:
    """One batch read. `cursor`: where the next batch starts (saved at once, so an
    interrupted read resumes there); `more`: the cursor is mid-way. `full`: these are all
    the items of the source (calendar window, task lists): the others are gone."""

    docs: list[Doc]
    cursor: str | None = None
    more: bool = False
    full: bool = False


class Api:
    """An authorised HTTP session with one service."""

    def __init__(self, token: str, base: str = "", headers: dict | None = None):
        self.base = base
        self.headers = {"Authorization": f"Bearer {token}", **(headers or {})}

    async def request(self, method: str, url: str, **kw) -> dict:
        full = url if url.startswith("http") else self.base + url
        async with client() as c:
            r = await c.request(
                method, full, headers={**self.headers, **kw.pop("headers", {})}, **kw
            )
        if r.status_code == 401:
            raise Reconnect("a ligação expirou: liga a conta de novo")
        if r.status_code == 403:
            raise ConnectorError("a conta não deu acesso a isto (falta uma permissão)")
        if r.status_code == 429:
            raise ConnectorError("o serviço pediu para esperar (demasiados pedidos)")
        if r.status_code >= 400:
            raise ConnectorError(f"o serviço respondeu {r.status_code}: {r.text[:200]}")
        return r.json() if r.content else {}

    async def get(self, url: str, **params) -> dict:
        return await self.request(
            "GET", url, params={k: v for k, v in params.items() if v is not None}
        )

    async def post(self, url: str, body: dict | None = None) -> dict:
        return await self.request("POST", url, json=body or {})

    async def patch(self, url: str, body: dict) -> dict:
        return await self.request("PATCH", url, json=body)


def when(value: str | None) -> dt.datetime | None:
    """An ISO time from a service, as an aware datetime (UTC when it says nothing)."""
    if not value:
        return None
    try:
        at = dt.datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if at.tzinfo is None:
        at = at.replace(tzinfo=dt.UTC)
    return at
