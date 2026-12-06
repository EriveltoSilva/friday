"""open_file: one of the user's files, from any conversation, project or agent, shown on
the screen (the client opens what comes in `show`), by text and by voice."""

import os
import uuid

from src.agents import workspace
from src.agents.enums import Channel
from src.agents.tools import TOOLS, ToolContext
from tests.agents.test_loop import ask
from tests.conftest import signup


async def _user(client) -> tuple[dict, uuid.UUID, str]:
    auth = await signup(client)
    user_id = uuid.UUID((await client.get("/auth/me", headers=auth)).json()["id"])
    old = (await client.post("/chats", headers=auth, json={"title": "Curso de dados"})).json()["id"]
    return auth, user_id, old


def _write(settings, user_id, area, path, text="<html><body>olá</body></html>", age=0):
    folder = workspace.area_dir(settings, user_id, area)
    workspace.write_file(settings, user_id, folder, path, text, False)
    if age:
        t = (folder / path).stat().st_mtime - age
        os.utime(folder / path, (t, t))


async def test_it_finds_a_page_from_a_past_conversation(settings, client, tmp_path):
    settings.workspace_dir = tmp_path / "ws"
    auth, user_id, old = await _user(client)
    _write(settings, user_id, f"chats/{old}", "site/data-engineering.html")
    _write(settings, user_id, f"chats/{old}", "notas/data_engineering_v0.md", "rascunho", age=3600)
    _write(settings, user_id, f"agents/{uuid.uuid4()}", "outro.html")
    other = uuid.uuid4()  # someone else's files are never searched
    _write(settings, other, f"chats/{uuid.uuid4()}", "data-engineering-rui.html")

    ctx = ToolContext(settings, user_id, None, Channel.VOICE)
    out = await TOOLS["open_file"].run(ctx, {"name": "data engineering"})
    assert out["opened"] == "data-engineering.html"
    assert out["from"] == "a conversa «Curso de dados»"
    assert out["show"] == {
        "area": f"chats/{old}",
        "path": "site/data-engineering.html",
        "name": "data-engineering.html",
        "page": True,
    }
    assert out["also_found"] == ["data_engineering_v0.md (notas/data_engineering_v0.md)"]
    exact = await TOOLS["open_file"].run(ctx, {"name": "notas/data_engineering_v0.md"})
    assert exact["show"]["page"] is False
    agent = await TOOLS["open_file"].run(ctx, {"name": "outro"})
    assert agent["from"] == "o agente"  # the agent row is gone: just the kind
    assert "não encontrei" in (await TOOLS["open_file"].run(ctx, {"name": "orçamento"}))["error"]
    assert "não encontrei" in (await TOOLS["open_file"].run(ctx, {"name": "  "}))["error"]

    # the client fetches it with the session: only from the user's own areas
    show = out["show"]
    r = await client.get(
        "/me/files", headers=auth, params={"area": show["area"], "path": show["path"]}
    )
    assert r.status_code == 200 and "olá" in r.text
    bad = {"area": "../x", "path": "a"}
    assert (await client.get("/me/files", headers=auth, params=bad)).status_code == 400
    missing = {"area": show["area"], "path": "nada.html"}
    assert (await client.get("/me/files", headers=auth, params=missing)).status_code == 404
    rui = await signup(client, username="rui", email="rui@empresa.ao")
    r = await client.get(
        "/me/files", headers=rui, params={"area": show["area"], "path": show["path"]}
    )
    assert r.status_code == 404  # Rui's workspace has no such area


async def test_by_text_the_answer_carries_what_to_show(settings, client, agent, tmp_path):
    settings.workspace_dir = tmp_path / "ws"
    auth, user_id, old = await _user(client)
    _write(settings, user_id, f"chats/{old}", "data-engineering.html")
    chat = (await client.post("/chats", headers=auth, json={})).json()["id"]
    agent["script"] = [
        {"tool_calls": [{"id": "c1", "name": "open_file", "args": {"name": "data engineering"}}]}
    ]
    _, events = await ask(client, auth, chat, "Abre o html de data engineering")
    tool = next(e for e in events if e["type"] == "tool")
    assert tool["show"]["path"] == "data-engineering.html"


def test_find_with_nothing():
    from src.core.config import Settings

    s = Settings(workspace_dir="/nao/existe")
    assert workspace.find(s, uuid.uuid4(), "x") == []
