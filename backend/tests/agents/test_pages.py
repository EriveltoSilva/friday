"""J14: pages checked before delivery, the coding engine, and the files of a conversation."""

import asyncio
import uuid

import pytest

from src.agents import pages
from src.agents.policy import decide
from src.agents.tools import TOOLS, ToolContext
from src.jobs import queue
from tests.agents.test_loop import ask, call
from tests.conftest import signup
from tests.jobs.test_agents import s, start  # noqa: F401  (the fixture)

GOOD = """<!DOCTYPE html><html><head><meta name="viewport" content="width=device-width">
<title>Crédito</title><style>h1{color:red}</style></head>
<body><h1>Crédito</h1><script>console.log(1)</script></body></html>"""


def test_a_good_page_passes():
    assert pages.check_page(GOOD) == []


@pytest.mark.parametrize(
    ("html", "problem"),
    [
        ("<html><head><title>x</title></head><body></body></html>", "DOCTYPE"),
        ("<!DOCTYPE html><html><body>x</body></html>", "<head>, <title>"),
        (GOOD.replace("</script>", ""), "<script> não está fechado"),
        (GOOD.replace("<script>", '<script src="https://cdn.x/a.js">'), "de fora"),
        (GOOD.replace("<style>", '<link rel="stylesheet" href="//cdn.x/a.css"><style>'), "de fora"),
        (GOOD.replace('<meta name="viewport" content="width=device-width">', ""), "viewport"),
        (GOOD + "x" * 2_000_001, "grande demais"),
    ],
)
def test_page_problems(html, problem):
    assert any(problem in p for p in pages.check_page(html))


async def test_the_build_tools(s, tmp_path):  # noqa: F811
    ctx = ToolContext(s, uuid.uuid4(), uuid.uuid4())
    await TOOLS["write_file"].run(ctx, {"path": "index.html", "content": GOOD})
    await TOOLS["write_file"].run(ctx, {"path": "mau.html", "content": "<p>x"})
    assert (await TOOLS["check_page"].run(ctx, {}))["ok"] is True
    bad = await TOOLS["check_page"].run(ctx, {"path": "mau.html"})
    assert bad["ok"] is False and bad["problems"]
    assert "não existe" in (await TOOLS["check_page"].run(ctx, {"path": "nada.html"}))["error"]
    from src.agents import workspace

    folder = workspace.area_dir(s, ctx.user_id, ctx.workspace())
    (folder / "img.png").write_bytes(b"x")
    assert "não é uma página" in (await TOOLS["check_page"].run(ctx, {"path": "img.png"}))["error"]

    assert decide(TOOLS["run_builder"], {"task": "x"}).level == "ask"


async def test_an_agent_page_is_checked_and_reviewed(s, client, agent):  # noqa: F811
    auth = await signup(client)
    chat_id = await start(client, auth)
    user_id = uuid.UUID((await client.get("/auth/me", headers=auth)).json()["id"])
    ctx = ToolContext(s, user_id, uuid.UUID(chat_id))
    await TOOLS["send_agent"].run(ctx, {"type": "builder", "title": "Site", "brief": "faz"})
    agent["script"] = [
        {"tool_calls": [call("write_file", path="index.html", content="<p>sem nada")]},
        {"text": ["Fiz o site."]},
    ]
    await queue.tick(s, wait=True)
    agent["script"] = [
        {"tool_calls": [call("check_page", path="index.html")]},
        {"text": ["Falta o DOCTYPE."]},
    ]
    await queue.tick(s, wait=True)  # the builder's work is reviewed by default
    assert "revisor" in agent["stream"][-1]["system"]
    messages = (await client.get(f"/chats/{chat_id}/messages", headers=auth)).json()
    assert "Verificação das páginas" in messages[-1]["content"]
    assert "**Revisão:** Falta o DOCTYPE." in messages[-1]["content"]


async def test_the_files_of_a_conversation(s, client, agent):  # noqa: F811
    auth = await signup(client)
    chat_id = await start(client, auth)
    agent["script"] = [{"tool_calls": [call("write_file", path="site/index.html", content=GOOD)]}]
    await ask(client, auth, chat_id, "Faz uma página")
    files = (await client.get(f"/chats/{chat_id}/files", headers=auth)).json()
    assert files == [{"path": "site/index.html", "bytes": len(GOOD.encode())}]
    page = await client.get(f"/chats/{chat_id}/files/site/index.html", headers=auth)
    assert page.text == GOOD and "attachment" in page.headers["content-disposition"]
    assert (await client.get(f"/chats/{chat_id}/files/nada", headers=auth)).status_code == 404
    other = await signup(client, "rui", "rui@empresa.ao")
    assert (await client.get(f"/chats/{chat_id}/files", headers=other)).status_code == 404


@pytest.mark.parametrize(
    ("choice", "where", "pc", "server", "found"),
    [
        ("auto", "auto", None, [], "Não há nenhum agente de código"),
        ("auto", "auto", ["claude"], ["codex"], ("pc", "claude")),  # the PC first
        ("auto", "auto", [], ["codex"], ("server", "codex")),
        ("codex", "auto", ["claude"], ["codex"], ("server", "codex")),
        ("claude", "server", ["claude"], ["codex"], "Claude Code não está disponível no servidor"),
        ("auto", "pc", None, ["claude"], "PC do utilizador não está ligado"),
        ("auto", "pc", [], ["claude"], "não há agente de código disponível no teu PC"),
        ("codex", "auto", ["claude"], [], "Codex não está disponível no teu PC nem no servidor"),
        ("none", "auto", ["claude"], ["claude"], "desligou"),
        (None, "server", ["claude"], [], "administrador desativou o agente"),
        (None, "auto", ["claude"], [], ("pc", "claude")),  # off on the server: the PC still works
        (None, "auto", None, [], "Não há nenhum agente"),
    ],
)
def test_choosing_the_engine(choice, where, pc, server, found):
    from src.agents import engines

    where_installed = {
        "server_enabled": choice is not None,  # None: the administrator turned it off
        "pc": {"online": pc is not None, "name": "PC", "engines": pc or []},
        "server": server,
    }
    try:
        picked = engines.pick(choice or "auto", where, where_installed)
    except engines.EngineError as e:
        picked = str(e)
    if isinstance(found, tuple):
        assert picked == found
    else:
        assert found in picked


async def test_the_engine_on_the_server(s, client, monkeypatch):  # noqa: F811
    from src.agents import engines, sandbox, workspace

    auth = await signup(client)
    user_id = uuid.UUID((await client.get("/auth/me", headers=auth)).json()["id"])
    yes = ToolContext(s, user_id, uuid.uuid4(), confirmed=True)
    builder = TOOLS["run_builder"]
    assert "diz a tarefa" in (await builder.run(yes, {"task": " "}))["error"]

    # nothing anywhere: it says so, and nothing runs
    seen = (await client.get("/chats/engines", headers=auth)).json()
    assert seen == {
        "names": {"claude": "Claude Code", "codex": "Codex"},
        "pc": {"online": False, "name": None, "engines": []},
        "server": [],
        "server_enabled": True,
    }
    assert "Não há nenhum agente" in (await builder.run(yes, {"task": "faz"}))["error"]

    # the server's image, with docker: it runs there, in its container
    runs = []

    async def fake_run(settings, folder, engine, task):
        runs.append((engine, task))
        (folder / "calc.py").write_text("print(1)")
        return {"exit_code": 0, "output": f"{engine} ok", "timed_out": False}

    monkeypatch.setattr(sandbox, "available", lambda: True)
    monkeypatch.setenv("OPENAI_API_KEY", "sk-teste")
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
    monkeypatch.setattr(sandbox, "run_engine", fake_run)
    s2 = s.model_copy(update={"engine_image": "baio-engine", "server_engines": ["codex", "x"]})
    assert engines.on_server(s2) == ["codex"]
    with_both = s2.model_copy(update={"server_engines": ["claude", "codex"]})
    assert engines.on_server(with_both, {"OPENAI_API_KEY": "k"}) == ["codex"]  # no Anthropic key
    assert engines.on_server(with_both, {}) == []
    yes = ToolContext(s2, user_id, yes.chat_id, confirmed=True)
    no = ToolContext(s2, user_id, yes.chat_id)
    assert "sim" in (await builder.run(no, {"task": "faz"}))["error"]
    out = await builder.run(yes, {"task": "faz uma calculadora"})
    assert out["engine"] == "Codex" and out["where"] == "server" and "calc.py" in out["files"]
    assert runs == [("codex", "faz uma calculadora")]
    r = await client.patch("/me/settings", headers=auth, json={"engine": "claude"})
    assert r.json()["engine"] == "claude"
    assert "Claude Code não está" in (await builder.run(yes, {"task": "faz"}))["error"]
    bad = await client.patch("/me/settings", headers=auth, json={"engine_where": "lua"})
    assert bad.status_code == 422

    # the administrator turns it off on the server: not offered there, and the builder is told
    off = ToolContext(s2.model_copy(update={"engines_enabled": False}), user_id, yes.chat_id, True)
    assert "desativado pelo administrador" in (await builder.run(off, {"task": "faz"}))["error"]
    await client.patch("/me/settings", headers=auth, json={"engine_where": "server"})
    assert "administrador desativou" in (await builder.run(off, {"task": "faz"}))["error"]
    await client.patch("/me/settings", headers=auth, json={"engine_where": "auto"})
    from src.core.config import get_settings
    from src.main import app

    app.dependency_overrides[get_settings] = lambda: off.settings
    seen = (await client.get("/chats/engines", headers=auth)).json()
    assert seen["server_enabled"] is False and seen["server"] == []
    app.dependency_overrides[get_settings] = lambda: s

    async def slow(settings, folder, engine, task):
        return {"exit_code": None, "output": "a meio", "timed_out": True}

    monkeypatch.setattr(sandbox, "run_engine", slow)
    await client.patch("/me/settings", headers=auth, json={"engine": "auto"})
    assert "demorou" in (await builder.run(yes, {"task": "faz"}))["error"]
    assert workspace.area_dir(s2, user_id, yes.workspace()).exists()


async def test_the_engine_on_the_pc(s, client):  # noqa: F811
    from src.devices import hub, routes, services
    from tests.devices.test_devices import FakePC, until

    auth = await signup(client)
    user_id = uuid.UUID((await client.get("/auth/me", headers=auth)).json()["id"])
    yes = ToolContext(s, user_id, uuid.uuid4(), confirmed=True)
    code = (await client.post("/devices/pairings", headers=auth)).json()["code"]
    paired = await client.post(
        "/devices/pair", json={"username": "ana", "code": code, "name": "PC", "platform": "win32"}
    )
    token = paired.json()["token"]
    assert (await services.authenticate(token))[1] == user_id
    sent = []

    def answer(cmd, args):
        if cmd == "engines":
            yield {"ok": True, "engines": ["claude"]}
        if cmd == "engine":
            sent.append(args)
            yield {"ok": True, "engine": "Claude Code", "where": "pc", "files": ["calc.py"]}

    fake = FakePC(answer)
    task = asyncio.create_task(routes.connect(fake, token=token))
    try:
        for _ in range(100):
            seen = (await client.get("/chats/engines", headers=auth)).json()
            if seen["pc"]["engines"]:
                break
            await asyncio.sleep(0.02)
        assert seen["pc"] == {"online": True, "name": "PC", "engines": ["claude"]}
        assert "autoriza uma pasta" in (await TOOLS["run_builder"].run(yes, {"task": "x"}))["error"]
        await client.patch("/me/settings", headers=auth, json={"pc_folders": ["C:\\Projetos"]})
        out = await TOOLS["run_builder"].run(yes, {"task": "faz uma calculadora"})
        assert out["where"] == "pc" and out["files"] == ["calc.py"]
        assert sent[0]["engine"] == "claude" and sent[0]["confirmed"] is True
        assert sent[0]["folder"].startswith("C:\\Projetos\\BAIO\\")
        await TOOLS["run_builder"].run(yes, {"task": "x", "folder": "C:\\Projetos\\app"})
        assert sent[1]["folder"] == "C:\\Projetos\\app"
        # on the server only, and the server has none
        await client.patch("/me/settings", headers=auth, json={"engine_where": "server"})
        assert "servidor" in (await TOOLS["run_builder"].run(yes, {"task": "x"}))["error"]
    finally:
        await fake.close()
        await asyncio.wait_for(task, 2)
    await until(lambda: not hub.online(user_id))
    from src.agents.tools.build import pc_folder

    assert pc_folder(["/home/ana/proj/"], "", "chats/1") == "/home/ana/proj/BAIO/chats-1"


def test_the_engine_container(settings, tmp_path):
    from src.agents import sandbox

    image = settings.model_copy(update={"engine_image": "baio-engine"})
    environ = {"ANTHROPIC_API_KEY": "sk-segredo", "GEMINI_API_KEY": "g", "PATH": "/bin"}
    args = sandbox.engine_args(image, tmp_path, "claude", "baio-engine-x", environ)
    assert args[args.index("-v") + 1] == f"{tmp_path}:/work:rw"  # only the agent's folder
    assert "--read-only" in args and "--cap-drop" in args and "1000:1000" in args
    assert args[args.index("ANTHROPIC_API_KEY") - 1] == "-e"  # by name: never its value
    assert "sk-segredo" not in " ".join(args) and "GEMINI_API_KEY" not in args
    assert args[-6:] == sandbox.ENGINE_ARGS["claude"]  # no task in the arguments: on stdin
    codex = sandbox.engine_args(image, tmp_path, "codex", "n", environ)
    assert "OPENAI_API_KEY" not in codex  # not set: not passed
    env = sandbox.client_env({**environ, "BAIO_JWT_SECRET": "x", "DOCKER_HOST": "ssh://w"})
    assert env == {"ANTHROPIC_API_KEY": "sk-segredo", "PATH": "/bin", "DOCKER_HOST": "ssh://w"}
