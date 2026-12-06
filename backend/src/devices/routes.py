"""POST   /devices/pairings            a code to pair a PC (10 minutes)       -> {code, expires_at}
POST   /devices/pair {username, code, name, platform}   (the PC; no session) -> {device_id, token}
GET    /devices                     my PCs, and which are connected
DELETE /devices/{id}                unpair (it disconnects at once)
POST   /devices/stop                stop whatever my PCs are doing (the PARAR button)
WS     /devices/connect?token=      the PC's connection (devices/hub.py has the protocol)
"""

import asyncio
import contextlib
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, Query, WebSocket, WebSocketDisconnect

from src.core.security import CurrentUser
from src.devices import hub, relay, services
from src.devices.schemas import DeviceSummary, PairDeviceRequest, PairedResponse, PairingResponse
from src.devices.services import DeviceService, get_device_service

router = APIRouter(prefix="/devices", tags=["devices"])
Service = Annotated[DeviceService, Depends(get_device_service)]
SEEN_EVERY = 60  # seconds between "last seen" updates of a connected PC


@router.post("/pairings", status_code=201)
async def start_pairing(user: CurrentUser, service: Service) -> PairingResponse:
    return await service.start_pairing(user)


@router.post("/pair", status_code=201)
async def pair(body: PairDeviceRequest, service: Service) -> PairedResponse:
    return await service.pair(body)


@router.get("")
async def my_devices(user: CurrentUser, service: Service) -> list[DeviceSummary]:
    return await service.mine(user)


@router.delete("/{device_id}", status_code=204)
async def unpair(device_id: uuid.UUID, user: CurrentUser, service: Service) -> None:
    await service.revoke(user, device_id)


@router.post("/stop")
async def stop(user: CurrentUser, service: Service) -> dict:
    return {"told": await service.stop(user)}


@router.websocket("/connect")
async def connect(ws: WebSocket, token: Annotated[str, Query(max_length=128)] = "") -> None:
    who = await services.authenticate(token) if token else None
    if not who:
        await ws.close(code=4401, reason="emparelha este PC de novo")
        return
    await ws.accept()
    device_id, user_id, name = who
    link = hub.Link(ws=ws, device_id=device_id, user_id=user_id, name=name)
    hub.attach(link)
    await relay.connected(device_id)
    learning = asyncio.create_task(_learn_engines(link))
    loop = asyncio.get_running_loop()
    last_seen = loop.time()
    try:
        while True:
            msg = await ws.receive_json()
            if isinstance(msg, dict):
                hub.received(link, msg)
            if loop.time() - last_seen > SEEN_EVERY:
                last_seen = loop.time()
                await services.seen(device_id)
    except (WebSocketDisconnect, ValueError, RuntimeError):
        pass
    finally:
        learning.cancel()
        hub.detach(link)
        with contextlib.suppress(Exception):
            await relay.disconnected(device_id)


ENGINES = ("claude", "codex")


async def _learn_engines(link: hub.Link) -> None:
    """Which agents for complex tasks the PC has (an older app doesn't say: none)."""
    found = await hub.ask_link(link, "engines", {}, 15)
    engines = [e for e in found.get("engines") or [] if e in ENGINES]
    with contextlib.suppress(Exception):
        await relay.save_engines(link.device_id, engines)
