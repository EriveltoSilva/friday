"""A PC connected to another server process: asked through Postgres (devices/relay.py).
Two processes are played by one, switching relay.INSTANCE."""

import asyncio
import datetime as dt
import uuid

from src.core.database import get_sessionmaker, utcnow
from src.devices import hub, relay, routes, services
from src.devices.models import Device, DeviceMessage
from tests.conftest import signup
from tests.devices.test_devices import FakePC, pair, until

HERE = relay.INSTANCE


async def as_process(monkeypatch, instance: str) -> None:
    """Be `instance` for a moment: read its messages and finish what they started."""
    monkeypatch.setattr(relay, "INSTANCE", instance)
    await relay.drain()
    while relay._tasks:
        await asyncio.gather(*list(relay._tasks))
        await relay.drain()
    monkeypatch.setattr(relay, "INSTANCE", HERE)


async def device(db_id: str) -> Device:
    async with get_sessionmaker()() as db:
        return await db.get(Device, uuid.UUID(db_id))


async def test_a_pc_on_another_process(settings, client, monkeypatch):
    auth = await signup(client)
    device_id, token = await pair(client, auth)
    user_id = (await services.authenticate(token))[1]

    def answer(cmd, args):
        if cmd == "engines":
            yield {"ok": True, "engines": ["claude", "vim"]}
        if cmd == "windows":
            yield {"ev": {"step": 1}}
            yield {"ok": True, "windows": [{"title": "Bloco de notas"}]}

    # the PC connects to process B (this test, as B)
    monkeypatch.setattr(relay, "INSTANCE", "b" * 32)
    fake = FakePC(answer)
    task = asyncio.create_task(routes.connect(fake, token=token))
    await until(lambda: hub.local(uuid.UUID(device_id)) is not None)
    await until(lambda: any(m.get("cmd") == "engines" for m in fake.sent))
    for _ in range(50):  # it says which engines it has (only those we know are kept)
        if (await device(device_id)).engines == ["claude"]:
            break
        await asyncio.sleep(0.02)
    monkeypatch.setattr(relay, "INSTANCE", HERE)
    row = await device(device_id)
    assert row.instance == "b" * 32 and row.engines == ["claude"] and relay.fresh(row)
    assert (await client.get("/devices", headers=auth)).json()[0]["online"] is True

    # an agent on process A asks: the message goes to B, B asks the PC, the result comes back
    link = hub._links.pop(uuid.UUID(device_id))  # A doesn't hold this connection
    progress = []
    asking = asyncio.create_task(hub.ask(user_id, "windows", {}, 5, on_progress=progress.append))
    await asyncio.sleep(0.1)
    hub._links[link.device_id] = link
    await as_process(monkeypatch, "b" * 32)
    hub._links.pop(link.device_id)
    await relay.drain()
    got = await asyncio.wait_for(asking, 2)
    assert got["windows"][0]["title"] == "Bloco de notas"
    assert progress == [{"step": 1}]

    # the PARAR button reaches it through B
    assert await hub.stop(user_id) == 1
    hub._links[link.device_id] = link
    await as_process(monkeypatch, "b" * 32)
    assert fake.sent[-1]["cmd"] == "stop"

    # a PC that left B meanwhile: B says so
    hub._links.pop(link.device_id)
    asking = asyncio.create_task(relay.ask_remote(row, "windows", {}, 5))
    await asyncio.sleep(0.1)
    await as_process(monkeypatch, "b" * 32)
    await relay.drain()
    assert "desligou" in (await asyncio.wait_for(asking, 2))["error"]

    # unpairing from A closes it on B
    hub._links[link.device_id] = link
    await client.delete(f"/devices/{device_id}", headers=auth)
    await as_process(monkeypatch, "b" * 32)
    await asyncio.wait_for(task, 2)
    assert fake.closed == 4401


async def test_dead_processes_and_lost_messages(settings, client, monkeypatch):
    auth = await signup(client)
    device_id, token = await pair(client, auth)
    user_id = (await services.authenticate(token))[1]
    await relay.connected(uuid.UUID(device_id))
    assert [d.id for d in await relay.online_devices(user_id)] == [uuid.UUID(device_id)]

    # a process that died stops refreshing its PCs: after a while they are offline
    async with get_sessionmaker()() as db:
        row = await db.get(Device, uuid.UUID(device_id))
        row.last_seen_at = utcnow() - dt.timedelta(minutes=5)
        db.add(DeviceMessage(instance="morto", body={"kind": "stop"}))
        old = DeviceMessage(instance="morto", body={"kind": "stop"})
        old.created_at = utcnow() - dt.timedelta(hours=1)
        db.add(old)
        await db.commit()
    assert await relay.online_devices(user_id) == []
    with __import__("pytest").raises(hub.Offline):
        await hub.ask(user_id, "windows", {}, 1)

    # the heartbeat refreshes this process's PCs and drops messages nobody read
    hub._links[uuid.UUID(device_id)] = hub.Link(FakePC(), uuid.UUID(device_id), user_id, "PC")
    try:
        await relay.heartbeat_once()
    finally:
        hub._links.clear()
    assert len(await relay.online_devices(user_id)) == 1
    async with get_sessionmaker()() as db:
        left = (await db.scalars(__import__("sqlalchemy").select(DeviceMessage))).all()
    assert len(left) == 1  # the recent one stays for its process

    # a process that never answers: the request gives up
    row = (await relay.online_devices(user_id))[0]
    row.instance = "morto"
    monkeypatch.setattr(relay, "SLACK_S", 0)
    got = await relay.ask_remote(row, "windows", {}, 0.05)
    assert "não respondeu" in got["error"]

    # disconnecting clears it only if it is still on this process
    await relay.disconnected(uuid.UUID(device_id))
    assert (await device(device_id)).instance is None
    assert relay.channel("ab") == "baio_ab"
