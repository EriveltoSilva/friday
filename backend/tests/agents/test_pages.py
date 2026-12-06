"""J14: pages checked before delivery, the coding engine, and the files of a conversation."""

import sys
import uuid

import pytest

from src.agents import pages
from src.agents.policy import decide
from src.agents.tools import TOOLS, ToolContext
from src.agents.tools.build import builder_args, engine_env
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

    builder = TOOLS["run_builder"]
    assert decide(builder, {"task": "x"}).level == "ask"
    yes = ToolContext(s, ctx.user_id, ctx.chat_id, confirmed=True)
    assert "diz a tarefa" in (await builder.run(yes, {"task": " "}))["error"]
    script = "import sys, pathlib; pathlib.Path('feito.txt').write_text(sys.argv[1]); print('ok')"
    engine = s.model_copy(update={"builder_command": f'{sys.executable} -c "{script}" {{task}}'})
    no = ToolContext(engine, ctx.user_id, ctx.chat_id)
    assert "sim" in (await builder.run(no, {"task": "x"}))["error"]
    yes = ToolContext(engine, ctx.user_id, ctx.chat_id, confirmed=True)
    out = await builder.run(yes, {"task": "faz um site; rm -rf /"})
    assert out["exit_code"] == 0 and "feito.txt" in out["files"]
    assert out["engine"] == "O do servidor"
    assert (folder / "feito.txt").read_text() == "faz um site; rm -rf /"  # one argument, no shell
    slow = engine.model_copy(
        update={
            "builder_command": f"{sys.executable} -c 'import time; time.sleep(5)'",
            "builder_timeout_s": 1,
        }
    )
    late = await builder.run(ToolContext(slow, ctx.user_id, None, confirmed=True), {"task": "x"})
    assert "demorou" in late["error"]
    assert builder_args("codex exec {task} --quiet", "a b") == ["codex", "exec", "a b", "--quiet"]
    env = engine_env({"PATH": "/bin", "BAIO_JWT_SECRET": "x", "GEMINI_API_KEY": "k", "HOME": "/h"})
    assert env == {"PATH": "/bin", "HOME": "/h"}  # the engine never gets our keys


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


def fake_engines(monkeypatch, tmp_path, *names):
    """Only these engines are "installed": small programs on PATH that leave a file."""
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir(parents=True, exist_ok=True)
    for name in names:
        program = bin_dir / name
        program.write_text(
            f"#!{sys.executable}\nimport pathlib, sys\n"
            f"pathlib.Path('{name}.txt').write_text(' '.join(sys.argv[1:]))\nprint('{name} ok')\n"
        )
        program.chmod(0o755)
    monkeypatch.setenv("PATH", str(bin_dir))


@pytest.mark.parametrize(
    ("installed", "choice", "found"),
    [
        ((), "auto", "nenhum motor de código instalado"),
        ((), "claude", "Claude Code não está instalado"),
        ((), "codex", "Codex não está instalado"),
        (("claude", "codex"), "none", "desligou"),
        (("codex",), "claude", "Claude Code não está instalado"),
        (("claude", "codex"), "auto", "Claude Code"),
        (("codex",), "auto", "Codex"),
        (("claude", "codex"), "codex", "Codex"),
    ],
)
def test_choosing_the_engine(settings, monkeypatch, tmp_path, installed, choice, found):
    from src.agents import engines

    fake_engines(monkeypatch, tmp_path, *installed)
    try:
        name, _ = engines.pick(settings, choice)
    except engines.EngineError as e:
        name = str(e)
    assert found in name


async def test_the_engine_the_user_chose(s, client, monkeypatch, tmp_path):  # noqa: F811
    from src.agents import workspace

    auth = await signup(client)
    user_id = uuid.UUID((await client.get("/auth/me", headers=auth)).json()["id"])
    yes = ToolContext(s, user_id, uuid.uuid4(), confirmed=True)
    builder = TOOLS["run_builder"]

    fake_engines(monkeypatch, tmp_path)  # none installed: it says so, and nothing runs
    engines_seen = (await client.get("/chats/engines", headers=auth)).json()
    assert engines_seen == [
        {"id": "claude", "name": "Claude Code", "installed": False},
        {"id": "codex", "name": "Codex", "installed": False},
    ]
    assert "nenhum motor" in (await builder.run(yes, {"task": "faz"}))["error"]

    fake_engines(monkeypatch, tmp_path, "claude", "codex")
    out = await builder.run(yes, {"task": "faz"})  # auto: the first installed
    assert out["engine"] == "Claude Code" and "claude ok" in out["output"]
    r = await client.patch("/me/settings", headers=auth, json={"engine": "codex"})
    assert r.json()["engine"] == "codex"
    out = await builder.run(yes, {"task": "faz um site"})
    assert out["engine"] == "Codex" and "codex.txt" in out["files"]
    folder = workspace.area_dir(s, user_id, yes.workspace())
    assert "faz um site" in (folder / "codex.txt").read_text()

    fake_engines(monkeypatch, tmp_path / "x")  # it was uninstalled after the user chose it
    assert "Codex não está instalado" in (await builder.run(yes, {"task": "faz"}))["error"]
    bad = await client.patch("/me/settings", headers=auth, json={"engine": "copilot"})
    assert bad.status_code == 422
    with_server = s.model_copy(update={"builder_command": "x {task}"})
    from src.agents import engines

    assert engines.listed(with_server)[0] == {
        "id": "server", "name": "O do servidor", "installed": True
    }  # fmt: skip
