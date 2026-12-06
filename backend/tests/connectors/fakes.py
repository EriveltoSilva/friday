"""A fake Microsoft Graph, Google and OAuth token endpoint (recorded-style answers, no real
accounts), behind httpx.MockTransport (src/connectors/http.py `transport`)."""

import base64
import json
import time
import uuid

import httpx
import jwt

from src.connectors import http
from src.connectors.models import ConnectorAccount, ConnectorSync
from src.core.database import get_sessionmaker, utcnow
from src.core.security import seal

ID_TOKEN = jwt.encode({"email": "erivelto@empresa.ao"}, "x" * 32, algorithm="HS256")


def iso(delta_minutes: int = 0) -> str:
    import datetime as dt

    at = utcnow() + dt.timedelta(minutes=delta_minutes)
    return at.strftime("%Y-%m-%dT%H:%M:%S.0000000")


class Fake:
    """Routes: (METHOD, path) -> a function(request) -> (status, json). Records calls."""

    def __init__(self):
        self.calls: list[tuple[str, str, dict]] = []
        self.routes: dict[tuple[str, str], object] = {}
        self.token_calls: list[dict] = []
        self.token_answer = {
            "access_token": "AT-1", "refresh_token": "RT-1", "expires_in": 3600,
            "id_token": ID_TOKEN,
        }  # fmt: skip

    def on(self, method: str, path: str, answer):
        self.routes[(method, path)] = answer

    def handler(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        body = {}
        if request.content:
            try:
                body = json.loads(request.content)
            except ValueError:
                body = dict(x.split("=", 1) for x in request.content.decode().split("&"))
        self.calls.append((request.method, path, body))
        if path.endswith("/token"):
            self.token_calls.append(body)
            answer = self.token_answer
            status = 400 if "error" in answer else 200
            return httpx.Response(status, json=answer)
        answer = self.routes.get((request.method, path))
        if answer is None:
            return httpx.Response(404, json={"error": "not found", "path": path})
        out = answer(request) if callable(answer) else answer
        status, data = out if isinstance(out, tuple) else (200, out)
        return httpx.Response(status, json=data)


def install(monkeypatch) -> Fake:
    fake = Fake()
    monkeypatch.setattr(http, "transport", httpx.MockTransport(fake.handler))
    return fake


def clients(settings) -> None:
    settings.oauth_clients = {
        "microsoft": {"id": "ms-app", "secret": "ms-secret", "tenant": "organizations"},
        "google": {"id": "g-app", "secret": "g-secret"},
    }


async def account(
    settings, user_id, connector="microsoft", expires_in=3600, options=None, **tokens
) -> uuid.UUID:
    """An account connected already (tokens sealed), with its sources."""
    from src.connectors.catalog import CATALOG

    secret = {
        "access_token": "AT-1", "refresh_token": "RT-1",
        "expires_at": int(time.time()) + expires_in, **tokens,
    }  # fmt: skip
    async with get_sessionmaker()() as db:
        acc = ConnectorAccount(
            user_id=user_id, connector=connector, label="eu@empresa.ao",
            secret=seal(settings, json.dumps(secret)), settings=options or {},
        )  # fmt: skip
        db.add(acc)
        await db.flush()
        for source in CATALOG[connector].sources:
            db.add(ConnectorSync(account_id=acc.id, source=source))
        await db.commit()
        return acc.id


def b64(text: str) -> str:
    return base64.urlsafe_b64encode(text.encode()).decode().rstrip("=")


async def source_of(account_id, source: str) -> uuid.UUID:
    from sqlalchemy import select

    async with get_sessionmaker()() as db:
        return await db.scalar(
            select(ConnectorSync.id).where(
                ConnectorSync.account_id == account_id, ConnectorSync.source == source
            )
        )


async def items_of(account_id) -> dict:
    """ref -> item, of one account."""
    from sqlalchemy import select

    from src.connectors.models import ConnectorItem

    async with get_sessionmaker()() as db:
        found = await db.scalars(
            select(ConnectorItem).where(ConnectorItem.account_id == account_id)
        )
        return {i.ref: i for i in found}


async def me(client, auth) -> uuid.UUID:
    return uuid.UUID((await client.get("/auth/me", headers=auth)).json()["id"])
