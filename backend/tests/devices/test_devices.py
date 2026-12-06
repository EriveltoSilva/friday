"""Pairing a PC, its connection (a fake PC on a fake WebSocket), and the agent's PC tools."""

import asyncio
import uuid

import pytest
from fastapi import WebSocketDisconnect

from src.agents.enums import Channel
from src.agents.policy import decide
from src.agents.tools import TOOLS, ToolContext
from src.agents.tools import pc as pc_tools
from src.devices import hub, routes, safety, services
from tests.conftest import signup

BYE = object()


class FakePC:
    """The PC's side of WS /devices/connect: answers each command with `answer(cmd, args)`."""

    def __init__(self, answer=None):
        self.inbox: asyncio.Queue = asyncio.Queue()
        self.sent: list[dict] = []
        self.accepted = False
        self.closed: int | None = None
        self.answer = answer

    async def accept(self):
        self.accepted = True

    async def close(self, code=1000, reason=""):
        self.closed = code
        self.inbox.put_nowait(BYE)

    async def send_json(self, msg):
        self.sent.append(msg)
        if self.answer and msg["cmd"] != "stop":
            for reply in self.answer(msg["cmd"], msg["args"]):
                self.inbox.put_nowait({"id": msg["id"], **reply})

    async def receive_json(self):
        msg = await self.inbox.get()
        if msg is BYE:
            raise WebSocketDisconnect
        return msg


async def pair(client, auth) -> tuple[str, str]:
    code = (await client.post("/devices/pairings", headers=auth)).json()["code"]
    r = await client.post(
        "/devices/pair",
        json={"username": "ana", "code": code, "name": "PC da Ana", "platform": "win32"},
    )
    assert r.status_code == 201, r.text
    return r.json()["device_id"], r.json()["token"]


async def until(cond, tries=100):
    for _ in range(tries):
        if cond():
            return
        await asyncio.sleep(0.01)
    raise AssertionError("não aconteceu")


async def test_pairing_and_listing(settings, client):
    auth = await signup(client)
    device_id, token = await pair(client, auth)
    assert len(token) > 30

    # a code works once
    r = await client.get("/devices", headers=auth)
    assert [(d["id"], d["name"], d["online"]) for d in r.json()] == [
        (device_id, "PC da Ana", False)
    ]
    assert (await services.authenticate(token))[0] == uuid.UUID(device_id)
    assert await services.authenticate("errado") is None

    assert (await client.delete(f"/devices/{device_id}", headers=auth)).status_code == 204
    assert (await client.get("/devices", headers=auth)).json() == []
    assert await services.authenticate(token) is None
    assert (await client.delete(f"/devices/{device_id}", headers=auth)).status_code == 404


async def test_wrong_codes_kill_the_code(settings, client):
    auth = await signup(client)
    code = (await client.post("/devices/pairings", headers=auth)).json()["code"]
    wrong = f"{(int(code) + 1) % 1_000_000:06d}"
    body = {"username": "ana", "code": wrong, "name": "PC", "platform": "win32"}
    for _ in range(services.MAX_ATTEMPTS):
        assert (await client.post("/devices/pair", json=body)).status_code == 400
    # the right code no longer works either
    r = await client.post("/devices/pair", json={**body, "code": code})
    assert r.status_code == 400
    assert "pede um novo" in r.json()["detail"]
    # an unknown user gets the same answer
    r = await client.post("/devices/pair", json={**body, "username": "ninguem"})
    assert r.status_code == 400


async def test_the_connection_and_the_hub(settings, client):
    auth = await signup(client)
    device_id, token = await pair(client, auth)

    # a bad token is turned away before accepting
    bad = FakePC()
    await routes.connect(bad, token="")
    assert bad.closed == 4401 and not bad.accepted

    progress = []

    def answer(cmd, args):
        if cmd == "windows":
            yield {"ev": {"step": 1}}
            yield {"ok": True, "windows": [{"title": "Bloco de notas", "app": "notepad"}]}

    fake = FakePC(answer)
    task = asyncio.create_task(routes.connect(fake, token=token))
    await until(lambda: hub.online(uuid.UUID(device_id)) or hub._links)
    user_id = next(iter(hub._links.values())).user_id
    assert (await client.get("/devices", headers=auth)).json()[0]["online"] is True

    got = await hub.ask(user_id, "windows", {}, 2, on_progress=progress.append)
    assert got["windows"][0]["app"] == "notepad"
    assert progress == [{"step": 1}]

    # the PARAR button reaches the PC
    assert (await client.post("/devices/stop", headers=auth)).json() == {"told": 1}
    assert fake.sent[-1]["cmd"] == "stop"

    # a PC that doesn't answer: the request stops, and the PC is told to stop
    fake.answer = None
    got = await hub.ask(user_id, "ui", {}, 0.05)
    assert got["ok"] is False and "demorou" in got["error"]

    # unpairing disconnects it
    await client.delete(f"/devices/{device_id}", headers=auth)
    await asyncio.wait_for(task, 2)
    assert fake.closed == 4401
    assert hub.online(user_id) == []
    with pytest.raises(hub.Offline):
        await hub.ask(user_id, "windows", {}, 1)


async def test_a_pc_that_reconnects_or_leaves_fails_what_waits():
    user = uuid.uuid4()
    device = uuid.uuid4()
    old = hub.Link(ws=FakePC(), device_id=device, user_id=user, name="PC")
    hub.attach(old)
    waiting = asyncio.ensure_future(hub.ask(user, "ui", {}, 2))
    await until(lambda: old.waiting)
    new = hub.Link(ws=FakePC(), device_id=device, user_id=user, name="PC")
    hub.attach(new)
    assert (await waiting)["error"] == "o PC ligou-se de novo"
    hub.detach(old)  # the old one leaving doesn't drop the new
    assert hub.is_online(device)
    hub.received(new, {"id": "nada", "ev": {}})  # progress nobody waits for
    hub.received(new, {"id": "nada", "ok": True})
    hub.detach(new)
    assert not hub.is_online(device)


def test_safety():
    assert safety.hands_off("C:\\Windows\\System32\\cmd.exe") == "Linha de comandos"
    assert safety.hands_off("Windows PowerShell") == "PowerShell"
    assert safety.hands_off("Gestor de Tarefas") == "Gestor de Tarefas"
    assert safety.hands_off("Documento - Word") == ""
    assert safety.hands_off("CoreBanking.exe", ["corebanking"]) == "CoreBanking.exe"
    assert safety.hands_off("Core Banking - Operações", ["core banking"]) != ""

    assert safety.risky("Confirmar pagamento")
    assert safety.risky("Send")
    assert safety.risky("Apagar conta")
    assert not safety.risky("Guardar")
    assert not safety.risky("Abrir ficheiro")

    assert safety.check_plan([]) == "o plano não tem passos"
    assert "40" in safety.check_plan([{"do": "wait"}] * 41)
    assert "passo 2" in safety.check_plan([{"do": "wait"}, {"do": "format_disk"}])
    assert safety.check_plan([{"do": "fill", "target": 3, "value": "x"}]) == ""
    steps = [
        {"do": "fill", "target": 1, "value": "transferir 100"},  # typing isn't clicking
        {"do": "click_text", "text": "Transferir"},
        {"do": "click_text", "text": "Cancelar"},
    ]
    assert safety.risky_steps(steps) == ["Transferir"]


def test_pc_act_policy():
    act = TOOLS["pc_act"]
    ok = {"window": "Bloco de notas", "steps": [{"do": "type", "text": "olá"}]}
    assert decide(act, ok).level == "safe"
    assert decide(act, {"window": "cmd", "steps": ok["steps"]}).level == "block"
    assert decide(act, {"window": "x", "steps": []}).level == "block"
    risky = {"window": "Banco", "steps": [{"do": "click_text", "text": "Pagar"}]}
    verdict = decide(act, risky)
    assert verdict.level == "ask" and verdict.unskippable
    assert decide(act, risky, Channel.VOICE).level == "ask"  # by voice too: a spoken yes
    assert decide(TOOLS["pc_file"], {"action": "delete", "path": "C:\\x"}).level == "ask"


def test_inside_the_folders():
    folders = ["C:\\Users\\ana\\Documents\\BAIO", "D:/Relatórios/"]
    assert pc_tools.inside("C:\\Users\\ana\\Documents\\BAIO\\notas.txt", folders)
    assert pc_tools.inside("d:\\relatórios\\2026\\a.xlsx", folders)
    assert not pc_tools.inside("C:\\Users\\ana\\Documents\\BAIO", folders)  # the folder itself
    assert not pc_tools.inside("C:\\Users\\ana\\Documents\\BAIOX\\a.txt", folders)
    assert not pc_tools.inside("C:\\Users\\ana\\Documents\\BAIO\\..\\segredo.txt", folders)
    assert not pc_tools.inside("notas.txt", folders)
    assert not pc_tools.inside("C:\\a.txt", ["  "])


async def test_the_pc_tools(settings, client):
    auth = await signup(client)
    _, token = await pair(client, auth)
    user_id = (await services.authenticate(token))[1]
    ctx = ToolContext(settings=settings, user_id=user_id, chat_id=None)

    # no PC connected
    assert await pc_tools.pc_windows(ctx, {}) == pc_tools.OFFLINE

    seen = []

    def answer(cmd, args):
        seen.append((cmd, args))
        if cmd == "windows":
            shown = [
                {"title": "Linha de comandos", "app": "cmd"},
                {"title": "Bloco de notas", "app": "notepad"},
                "x",
            ]
            yield {"ok": True, "windows": shown}
        elif cmd == "act" and not args["confirmed"]:
            yield {"ok": False, "error": "precisa de confirmação", "done": []}
        else:
            yield {"ok": True, "done": [1]}

    fake = FakePC(answer)
    task = asyncio.create_task(routes.connect(fake, token=token))
    await until(lambda: hub.online(user_id))

    windows = (await pc_tools.pc_windows(ctx, {}))["windows"]
    assert windows[0]["hands_off"] is True and "hands_off" not in windows[1]

    assert "nunca toco" in (await pc_tools.pc_look(ctx, {"window": "PowerShell"}))["error"]
    assert await pc_tools.pc_look(ctx, {"window": "Bloco de notas"}) == {"done": [1]}

    steps = [{"do": "click_text", "text": "Pagar"}]
    refused = await pc_tools.pc_act(ctx, {"window": "Banco", "steps": steps})
    assert refused["error"] == "precisa de confirmação"
    args, label = await TOOLS["pc_act"].prepare(ctx, {"window": "Banco", "steps": steps})
    assert label == "Em «Banco», carregar em «Pagar»"
    yes = ToolContext(settings=settings, user_id=user_id, chat_id=None, confirmed=True)
    assert await pc_tools.pc_act(yes, args) == {"done": [1]}
    assert (
        "nunca toco" in (await pc_tools.pc_act(ctx, {"window": "regedit", "steps": steps}))["error"]
    )

    assert "1 e 12" in (await pc_tools.pc_guide(ctx, {"window": "x", "marks": []}))["error"]
    assert await pc_tools.pc_guide(ctx, {"window": "x", "marks": [{"text": "Ficheiro"}]})

    # files: only in the authorized folders, which the user chose
    file = {"action": "write", "path": "C:\\Dados\\a.txt", "content": "olá"}
    assert "pastas autorizadas" in (await pc_tools.pc_file(yes, file))["error"]
    r = await client.patch("/me/settings", headers=auth, json={"pc_folders": ["C:\\Dados"]})
    assert r.json()["pc_folders"] == ["C:\\Dados"]
    assert await pc_tools.pc_file(yes, file) == {"done": [1]}
    assert seen[-1][1]["folders"] == ["C:\\Dados"] and seen[-1][1]["confirmed"] is True
    move = {"action": "move", "path": "C:\\Dados\\a.txt", "to": "C:\\Outros\\a.txt"}
    assert "dentro das pastas" in (await pc_tools.pc_file(yes, move))["error"]
    assert "write, move" in (await pc_tools.pc_file(yes, {"action": "x", "path": "C:\\a"}))["error"]
    big = {**file, "content": "x" * (pc_tools.MAX_CONTENT + 1)}
    assert "grande" in (await pc_tools.pc_file(yes, big))["error"]
    assert (await TOOLS["pc_file"].prepare(ctx, move))[1].startswith("Mover")
    assert TOOLS["pc_file"].label({"action": "delete", "path": "C:\\a"}) == "Apagar C:\\a"

    await fake.close()
    await asyncio.wait_for(task, 2)


async def test_pc_files_open_and_screenshot(settings, client, tmp_path):
    import base64

    auth = await signup(client)
    _, token = await pair(client, auth)
    user_id = (await services.authenticate(token))[1]
    s = settings.model_copy(update={"workspace_dir": tmp_path / "ws"})
    ctx = ToolContext(settings=s, user_id=user_id, chat_id=uuid.uuid4())
    seen = []

    def answer(cmd, args):
        seen.append((cmd, args))
        if cmd == "capture" and args["window"] == "vazia":
            yield {"ok": True, "window": "vazia"}
        elif cmd == "capture":
            yield {"ok": True, "window": "Bloco de notas", "png": base64.b64encode(b"PNG").decode()}
        elif cmd == "files":
            yield {"ok": True, "files": [{"path": "a.txt"}]}
        else:
            yield {"ok": True, "opened": args["target"]}

    fake = FakePC(answer)
    task = asyncio.create_task(routes.connect(fake, token=token))
    await until(lambda: hub.online(user_id))

    assert "pastas autorizadas" in (await pc_tools.pc_files(ctx, {"action": "list"}))["error"]
    await client.patch("/me/settings", headers=auth, json={"pc_folders": ["C:\\Dados"]})
    assert (await pc_tools.pc_files(ctx, {"action": "list"}))["files"] == [{"path": "a.txt"}]
    assert seen[-1][1]["path"] == "C:\\Dados"
    assert "list, read" in (await pc_tools.pc_files(ctx, {"action": "x"}))["error"]
    outside = {"action": "read", "path": "C:\\Windows\\a.txt"}
    assert "dentro das pastas" in (await pc_tools.pc_files(ctx, outside))["error"]
    found = await pc_tools.pc_files(ctx, {"action": "search", "path": "C:\\Dados\\x", "query": "q"})
    assert found["files"] and seen[-1][1]["query"] == "q"

    assert (await pc_tools.pc_open(ctx, {"target": "https://bancobai.ao"}))["opened"]
    assert (await pc_tools.pc_open(ctx, {"target": "C:\\Dados\\r.pdf"}))["opened"]
    assert "programas" in (await pc_tools.pc_open(ctx, {"target": "C:\\Dados\\x.exe"}))["error"]
    assert "endereços web" in (await pc_tools.pc_open(ctx, {"target": "C:\\Win\\a.pdf"}))["error"]

    shot = await pc_tools.pc_screenshot(ctx, {"window": "Bloco de notas"})
    assert shot["saved"].startswith("capturas/janela-") and "png" not in shot
    assert "nunca toco" in (await pc_tools.pc_screenshot(ctx, {"window": "PowerShell"}))["error"]
    assert "imagem" in (await pc_tools.pc_screenshot(ctx, {"window": "vazia"}))["error"]
    assert TOOLS["pc_files"].label({}) == "A ver as pastas autorizadas no teu PC"

    await fake.close()
    await asyncio.wait_for(task, 2)
