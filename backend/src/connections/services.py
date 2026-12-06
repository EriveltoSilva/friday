"""MCP connections: added and removed only by the user (O meu agente: POST/DELETE
/connections), used by the agent through tools/connections.py while they are on.

    add(...)          check the address, list its tools (triaged), keep it, the key sealed
    tools_of(...)     the tools a connection offers (refreshed)
    call(...)         call one; `read_only` calls refuse tools that act

Tool descriptions are written by others: those that try to instruct the agent (the
same screening as skills) are dropped. Reading is free; acting is always confirmed.
"""

import re
import uuid
from urllib.parse import urlsplit

from sqlalchemy.ext.asyncio import AsyncSession

from src.connections import client
from src.connections.models import McpConnection
from src.connections.repositories import ConnectionRepository
from src.connections.schemas import (
    ConnectionSummary,
    CreateConnectionRequest,
    PatchConnectionRequest,
)
from src.core.addresses import metadata_host
from src.core.config import Settings, SettingsDep
from src.core.database import DbSession
from src.core.exceptions import BadRequestException, NotFoundException
from src.core.security import seal, unseal
from src.identity.models import User
from src.skills.screening import RULES

NAME = re.compile(r"^[a-z0-9][a-z0-9-]{1,38}$")
MAX_CONNECTIONS = 20
MAX_TOOLS = 60


class ConnectionError_(Exception):
    """Said to the model (or the user) as it is."""


async def check_url(settings: Settings, url: str) -> None:
    """Any MCP server the user wants, on the internet or inside the bank, http or https: the
    server decides what each user may see (their role), not the BAIO. The one exception is
    a cloud's metadata service (link-local addresses, after resolving): it is never an MCP
    server, and it hands out the server's own credentials. Checked on every call."""
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https"):
        raise ConnectionError_("o endereço do servidor MCP começa por https:// ou http://")
    host = (parts.hostname or "").lower().rstrip(".")
    if not host:
        raise ConnectionError_("endereço inválido")
    if await metadata_host(host, parts.port or (443 if parts.scheme == "https" else 80)):
        raise ConnectionError_("esse endereço é o serviço de metadados da nuvem, não um MCP")


def triage(tools: list[dict]) -> list[dict]:
    """Drop tools whose description tries to steer the agent."""
    kept = []
    for t in tools[:MAX_TOOLS]:
        text = f"{t['name']}\n{t['description']}"
        if any(rule.search(text) for rule, _ in RULES):
            continue
        kept.append(t)
    return kept


def _headers(settings: Settings, conn: McpConnection) -> dict[str, str]:
    if not conn.secret:
        return {}
    value = unseal(settings, conn.secret)
    if value is None:
        raise ConnectionError_(f"a chave de {conn.name} já não se lê: liga-o de novo")
    return {"Authorization": value if " " in value else f"Bearer {value}"}


async def add(
    db: AsyncSession, settings: Settings, user_id: uuid.UUID, name: str, url: str, key: str = ""
) -> dict:
    name = name.strip().lower()
    if not NAME.match(name):
        raise ConnectionError_("o nome é uma palavra curta (letras, números e hífen)")
    await check_url(settings, url)
    repo = ConnectionRepository(db)
    if await repo.by_name(user_id, name):
        raise ConnectionError_(f"já há uma ligação chamada {name}")
    if len(await repo.mine(user_id)) >= MAX_CONNECTIONS:
        raise ConnectionError_("já tens ligações a mais: remove uma")
    conn = McpConnection(
        user_id=user_id, name=name, url=url, secret=seal(settings, key) if key else None
    )
    try:
        conn.tools = triage(await client.list_tools(url, _headers(settings, conn)))
    except ConnectionError_:
        raise
    except Exception as e:
        raise ConnectionError_(f"não consegui falar com o servidor MCP: {e}") from e
    db.add(conn)
    await db.commit()
    return {"connected": name, "tools": [_brief(t) for t in conn.tools]}


def _brief(t: dict) -> dict:
    return {"name": t["name"], "description": t["description"][:200], "read_only": t["read_only"]}


async def _get(db: AsyncSession, user_id: uuid.UUID, name: str) -> McpConnection:
    conn = await ConnectionRepository(db).by_name(user_id, name.strip().lower())
    if not conn or not conn.enabled:  # off: for the agent it doesn't exist
        raise ConnectionError_(f"não há nenhuma ligação chamada {name}")
    return conn


async def tools_of(db: AsyncSession, settings: Settings, user_id: uuid.UUID, name: str) -> dict:
    conn = await _get(db, user_id, name)
    await check_url(settings, conn.url)
    try:
        conn.tools, conn.last_error = (
            triage(await client.list_tools(conn.url, _headers(settings, conn))),
            None,
        )
    except ConnectionError_:
        raise
    except Exception as e:
        conn.last_error = str(e)[:500]
    await db.commit()
    return {
        "connection": conn.name,
        "tools": [{**_brief(t), "schema": t["schema"]} for t in conn.tools],
    }


async def call(
    db: AsyncSession,
    settings: Settings,
    user_id: uuid.UUID,
    name: str,
    tool: str,
    args: dict,
    read_only: bool,
) -> dict:
    conn = await _get(db, user_id, name)
    known = next((t for t in conn.tools if t["name"] == tool), None)
    if not known:
        raise ConnectionError_(f"{conn.name} não tem a ferramenta {tool} (vê connection_tools)")
    if read_only and not known["read_only"]:
        raise ConnectionError_(f"{tool} faz alterações: usa use_connection, que pede o sim")
    await check_url(settings, conn.url)
    try:
        return await client.call_tool(conn.url, _headers(settings, conn), tool, args)
    except ConnectionError_:
        raise
    except Exception as e:
        return {"error": f"o servidor MCP falhou: {e}"}


class ConnectionService:
    def __init__(self, db: AsyncSession, settings: Settings):
        self.db = db
        self.settings = settings
        self.connections = ConnectionRepository(db)

    async def create(self, user: User, body: CreateConnectionRequest) -> ConnectionSummary:
        try:
            await add(self.db, self.settings, user.id, body.name, body.url, body.key)
        except ConnectionError_ as e:
            raise BadRequestException(str(e)) from e
        conn = await self.connections.by_name(user.id, body.name.strip().lower())
        return ConnectionSummary.model_validate(conn).model_copy(
            update={"has_key": bool(conn.secret)}
        )

    async def mine(self, user: User) -> list[ConnectionSummary]:
        return [
            ConnectionSummary.model_validate(c).model_copy(update={"has_key": bool(c.secret)})
            for c in await self.connections.mine(user.id)
        ]

    async def patch(
        self, user: User, conn_id: uuid.UUID, body: PatchConnectionRequest
    ) -> ConnectionSummary:
        conn = await self.connections.get_owned(conn_id, user.id)
        if not conn:
            raise NotFoundException("ligação não encontrada")
        conn.enabled = body.enabled
        await self.db.commit()
        return ConnectionSummary.model_validate(conn).model_copy(
            update={"has_key": bool(conn.secret)}
        )

    async def delete(self, user: User, conn_id: uuid.UUID) -> None:
        conn = await self.connections.get_owned(conn_id, user.id)
        if not conn:
            raise NotFoundException("ligação não encontrada")
        await self.db.delete(conn)
        await self.db.commit()


def get_connection_service(db: DbSession, settings: SettingsDep) -> ConnectionService:
    return ConnectionService(db, settings)
