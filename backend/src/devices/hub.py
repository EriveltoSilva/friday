"""The PCs connected right now, and the requests on their way to them.

    server -> PC   {"id", "cmd", "args"}
    PC -> server   {"id", "ev": {...}}                      progress (a step started...)
    PC -> server   {"id", "ok", "error"?, "done": [...], ...}  the result, once

One process holds the connections (WebSockets can't be shared), so the API runs with
one worker while PCs are connected; requests for a PC that isn't here fail fast.
"""

import asyncio
import contextlib
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field

from fastapi import WebSocket


@dataclass
class Link:
    ws: WebSocket
    device_id: uuid.UUID
    user_id: uuid.UUID
    name: str
    waiting: dict[str, asyncio.Future] = field(default_factory=dict)
    progress: dict[str, Callable[[dict], None]] = field(default_factory=dict)


class Offline(Exception):
    """No PC of this user is connected."""


_links: dict[uuid.UUID, Link] = {}  # by device


def online(user_id: uuid.UUID) -> list[Link]:
    return [link for link in _links.values() if link.user_id == user_id]


def is_online(device_id: uuid.UUID) -> bool:
    return device_id in _links


def attach(link: Link) -> None:
    old = _links.get(link.device_id)
    if old:
        _fail_all(old, "o PC ligou-se de novo")
    _links[link.device_id] = link


def detach(link: Link) -> None:
    if _links.get(link.device_id) is link:
        del _links[link.device_id]
    _fail_all(link, "o PC desligou-se a meio")


def _fail_all(link: Link, why: str) -> None:
    for fut in link.waiting.values():
        if not fut.done():
            fut.set_result({"ok": False, "error": why, "done": []})
    link.waiting.clear()


def received(link: Link, msg: dict) -> None:
    """A message from the PC: progress, or the result of a request."""
    rid = str(msg.get("id", ""))
    if "ev" in msg:
        on = link.progress.get(rid)
        if on:
            with contextlib.suppress(Exception):
                on(msg["ev"])
        return
    fut = link.waiting.pop(rid, None)
    link.progress.pop(rid, None)
    if fut and not fut.done():
        fut.set_result(msg)


async def ask(
    user_id: uuid.UUID,
    cmd: str,
    args: dict,
    timeout: float,
    on_progress: Callable[[dict], None] | None = None,
) -> dict:
    """Send a command to the user's PC (the one connected last) and wait for its result."""
    links = online(user_id)
    if not links:
        raise Offline
    link = links[-1]
    rid = uuid.uuid4().hex
    fut: asyncio.Future = asyncio.get_running_loop().create_future()
    link.waiting[rid] = fut
    if on_progress:
        link.progress[rid] = on_progress
    try:
        await link.ws.send_json({"id": rid, "cmd": cmd, "args": args})
        return await asyncio.wait_for(fut, timeout)
    except TimeoutError:
        with contextlib.suppress(Exception):
            await link.ws.send_json({"id": rid, "cmd": "stop", "args": {}})
        return {"ok": False, "error": "o PC demorou demais a responder; parei", "done": []}
    finally:
        link.waiting.pop(rid, None)
        link.progress.pop(rid, None)


async def stop(user_id: uuid.UUID) -> int:
    """Tell every PC of the user to stop what it is doing; how many were told."""
    told = 0
    for link in online(user_id):
        with contextlib.suppress(Exception):
            await link.ws.send_json({"id": "stop", "cmd": "stop", "args": {}})
            told += 1
    return told
