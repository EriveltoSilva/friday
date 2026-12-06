"""PCs connected to another server process. With many API instances and workers, the
agent that needs a PC is often not in the process holding its WebSocket: the message
goes through Postgres, which every instance already has (no broker to run).

    the PC connects       tbl_devices.instance = this process (and last_seen_at, every minute)
    ask a PC elsewhere    a row in tbl_device_messages for that process + NOTIFY baio_<it>
    that process          reads its rows, sends the command to the PC, and answers the same
                          way: progress ({kind: ev}) and the result ({kind: reply}), once

A process that dies stops refreshing its PCs' last_seen_at: after FRESH they count as
offline. NOTIFY only wakes the process; the rows are the messages (results can be big),
read once and deleted, and read again on (re)connecting, so none is lost.
"""

import asyncio
import contextlib
import datetime as dt
import logging
import uuid
from collections.abc import Callable

import psycopg
from sqlalchemy import delete, select, text, update

from src.core.config import Settings
from src.core.database import get_sessionmaker, utcnow
from src.devices.models import Device, DeviceMessage

log = logging.getLogger(__name__)

INSTANCE = uuid.uuid4().hex  # this process
FRESH = dt.timedelta(seconds=180)  # a PC seen longer ago than this is offline
HEARTBEAT_S = 60
KEEP = dt.timedelta(minutes=10)  # messages nobody read (their process died) go after this
SLACK_S = 10  # the other process stops the PC at the timeout; this waits a little longer

_pending: dict[str, asyncio.Future] = {}
_progress: dict[str, Callable[[dict], None]] = {}
_tasks: set[asyncio.Task] = set()
listening = False  # LISTEN is on (the health check reads it: src/health.py)


def channel(instance: str) -> str:
    return f"baio_{instance}"


def _spawn(coro) -> None:
    task = asyncio.create_task(coro)
    _tasks.add(task)
    task.add_done_callback(_tasks.discard)


async def send(instance: str, body: dict) -> None:
    async with get_sessionmaker()() as db:
        db.add(DeviceMessage(instance=instance, body=body))
        await db.execute(text("SELECT pg_notify(:c, '')"), {"c": channel(instance)})
        await db.commit()  # NOTIFY goes out with the commit


# --- where the PCs are -------------------------------------------------------------------


def fresh(device: Device, now: dt.datetime | None = None) -> bool:
    seen = device.last_seen_at
    return bool(device.instance and seen and seen > (now or utcnow()) - FRESH)


async def connected(device_id: uuid.UUID) -> None:
    async with get_sessionmaker()() as db:
        await db.execute(
            update(Device)
            .where(Device.id == device_id)
            .values(instance=INSTANCE, last_seen_at=utcnow())
        )
        await db.commit()


async def disconnected(device_id: uuid.UUID) -> None:
    async with get_sessionmaker()() as db:  # only if it didn't connect elsewhere since
        await db.execute(
            update(Device)
            .where(Device.id == device_id, Device.instance == INSTANCE)
            .values(instance=None, last_seen_at=utcnow())
        )
        await db.commit()


async def save_engines(device_id: uuid.UUID, engines: list[str]) -> None:
    async with get_sessionmaker()() as db:
        await db.execute(update(Device).where(Device.id == device_id).values(engines=engines))
        await db.commit()


async def online_devices(user_id: uuid.UUID) -> list[Device]:
    """The user's PCs connected to any process, the one seen last first."""
    async with get_sessionmaker()() as db:
        rows = await db.scalars(
            select(Device)
            .where(
                Device.user_id == user_id,
                Device.revoked_at.is_(None),
                Device.instance.is_not(None),
                Device.last_seen_at > utcnow() - FRESH,
            )
            .order_by(Device.last_seen_at.desc())
        )
        return list(rows)


# --- asking a PC on another process ------------------------------------------------------


async def ask_remote(
    device: Device,
    cmd: str,
    args: dict,
    timeout: float,
    on_progress: Callable[[dict], None] | None = None,
) -> dict:
    rid = uuid.uuid4().hex
    fut: asyncio.Future = asyncio.get_running_loop().create_future()
    _pending[rid] = fut
    if on_progress:
        _progress[rid] = on_progress
    try:
        await send(
            str(device.instance),
            {
                "kind": "cmd", "rid": rid, "device_id": str(device.id), "cmd": cmd,
                "args": args, "timeout": timeout, "reply_to": INSTANCE,
            },
        )  # fmt: skip
        return await asyncio.wait_for(fut, timeout + SLACK_S)
    except TimeoutError:
        return {"ok": False, "error": "o PC não respondeu a tempo", "done": []}
    finally:
        _pending.pop(rid, None)
        _progress.pop(rid, None)


async def _run_here(body: dict) -> None:
    from src.devices import hub  # it holds this process's connections

    rid, reply_to = body["rid"], body["reply_to"]
    link = hub.local(uuid.UUID(body["device_id"]))
    if not link:
        result = {"ok": False, "error": "o PC desligou-se", "done": []}
    else:
        result = await hub.ask_link(
            link,
            body["cmd"],
            body.get("args") or {},
            float(body.get("timeout") or 30),
            lambda ev: _spawn(send(reply_to, {"kind": "ev", "rid": rid, "ev": ev})),
        )
    await send(reply_to, {"kind": "reply", "rid": rid, "result": result})


async def handle(body: dict) -> None:
    from src.devices import hub

    kind = body.get("kind")
    if kind == "reply":
        fut = _pending.get(body.get("rid", ""))
        if fut and not fut.done():
            fut.set_result(body.get("result") or {})
    elif kind == "ev":
        on = _progress.get(body.get("rid", ""))
        if on:
            with contextlib.suppress(Exception):
                on(body.get("ev") or {})
    elif kind == "cmd":
        _spawn(_run_here(body))
    elif kind == "stop":
        await hub.stop_here(uuid.UUID(body["user_id"]))
    elif kind == "close":
        await hub.close_here(uuid.UUID(body["device_id"]), str(body.get("reason", "")))


async def drain() -> int:
    """Read (and delete) this process's messages, and handle them in order."""
    async with get_sessionmaker()() as db:
        rows = await db.execute(
            delete(DeviceMessage)
            .where(DeviceMessage.instance == INSTANCE)
            .returning(DeviceMessage.id, DeviceMessage.body)
        )
        bodies = [body for _, body in sorted(rows.all())]
        await db.commit()
    for body in bodies:
        try:
            await handle(body)
        except Exception:  # pragma: no cover - one bad message must not stop the others
            log.exception("mensagem de dispositivo")
    return len(bodies)


# --- the process's two loops (started in main.lifespan) ----------------------------------


async def listen(settings: Settings) -> None:  # pragma: no cover - runs for the process's life
    global listening
    url = settings.database_url.replace("postgresql+psycopg://", "postgresql://")
    wait = 1
    while True:
        try:
            async with await psycopg.AsyncConnection.connect(url, autocommit=True) as conn:
                await conn.execute(f'LISTEN "{channel(INSTANCE)}"')
                listening, wait = True, 1
                await drain()  # what came while nobody listened
                async for _ in conn.notifies():
                    await drain()
        except asyncio.CancelledError:
            listening = False
            raise
        except Exception:
            listening = False
            log.exception("relay dos dispositivos: a ligar de novo em %ss", wait)
            await asyncio.sleep(wait)
            wait = min(wait * 2, 30)


async def heartbeat_once() -> None:
    """This process's PCs are still here; messages left by dead processes go."""
    from src.devices import hub

    ids = hub.local_ids()
    async with get_sessionmaker()() as db:
        if ids:
            await db.execute(
                update(Device)
                .where(Device.id.in_(ids))
                .values(instance=INSTANCE, last_seen_at=utcnow())
            )
        await db.execute(delete(DeviceMessage).where(DeviceMessage.created_at < utcnow() - KEEP))
        await db.commit()


async def heartbeat() -> None:  # pragma: no cover - runs for the process's life
    while True:
        await asyncio.sleep(HEARTBEAT_S)
        try:
            await heartbeat_once()
        except Exception:
            log.exception("relay dos dispositivos: batimento")
