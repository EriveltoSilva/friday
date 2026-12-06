"""Talking to a remote MCP server (Streamable HTTP, the official `mcp` SDK): its tools,
and calling one. Nothing here decides anything: services.py checks before calling."""

from contextlib import asynccontextmanager

import httpx2
from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

TIMEOUT_S = 30
MAX_RESULT = 30_000


@asynccontextmanager
async def _session(url: str, headers: dict[str, str]):
    async with (
        httpx2.AsyncClient(headers=headers, timeout=TIMEOUT_S) as http,
        streamable_http_client(url, http_client=http) as (read, write),
        ClientSession(read, write) as session,
    ):
        await session.initialize()
        yield session


async def list_tools(url: str, headers: dict[str, str]) -> list[dict]:
    async with _session(url, headers) as session:
        listed = await session.list_tools()
    out = []
    for t in listed.tools:
        hints = t.annotations
        out.append(
            {
                "name": t.name,
                "description": (t.description or "")[:1000],
                "schema": t.input_schema,
                "read_only": bool(hints and hints.read_only_hint),
            }
        )
    return out


async def call_tool(url: str, headers: dict[str, str], name: str, args: dict) -> dict:
    async with _session(url, headers) as session:
        result = await session.call_tool(name, args)
    texts = [c.text for c in getattr(result, "content", []) or [] if getattr(c, "text", None)]
    text = "\n".join(texts)
    out: dict = {"text": text[:MAX_RESULT]}
    if getattr(result, "is_error", False):
        out["error"] = text[:500] or "a ferramenta falhou"
    return out
