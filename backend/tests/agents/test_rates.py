"""How often each user may run a tool (agents/rates.py): the defaults from the settings,
and what the administrator changed for one user (the admin page)."""

import uuid

from src.agents import rates
from src.agents import voice as agent_voice
from src.agents.enums import Channel
from src.agents.tools import ToolContext
from tests.agents.test_loop import ask, call, new_chat
from tests.conftest import make_admin, signup


async def user_id_of(client, auth) -> str:
    return (await client.get("/auth/me", headers=auth)).json()["id"]


async def test_defaults_from_the_settings_changed_per_user(settings, client):
    admin = await signup(client)
    rui = await signup(client, username="rui", email="rui@empresa.ao")
    rui_id = await user_id_of(client, rui)
    url = f"/admin/users/{rui_id}/tool-limits"
    assert (await client.get(url, headers=rui)).status_code == 403
    await make_admin()

    # a new user: the settings, nothing saved
    got = (await client.get(url, headers=admin)).json()
    assert got["every"] == {
        "name": "*",
        "source": "settings",
        "shared": True,
        "per_minute": 30,
        "per_hour": 600,
    }
    tools = {t["name"]: t for t in got["tools"]}
    assert tools["web_fetch"] == {
        "name": "web_fetch",
        "source": "settings",
        "shared": False,
        "per_minute": 20,
        "per_hour": 300,
    }
    assert tools["read_file"]["shared"] is True and tools["read_file"]["per_minute"] == 30

    # the settings change: whoever has nothing of their own follows them
    settings.tool_rate_per_minute = 12
    assert (await client.get(url, headers=admin)).json()["every"]["per_minute"] == 12

    # the administrator changes Rui's: his own, and only his
    body = {
        "every": {"per_minute": 5, "per_hour": 0},
        "tools": {"web_fetch": {"per_minute": 2, "per_hour": 10}},
    }
    saved = (await client.put(url, headers=admin, json=body)).json()
    tools = {t["name"]: t for t in saved["tools"]}
    assert saved["every"]["source"] == "user" and saved["every"]["per_minute"] == 5
    assert tools["web_fetch"]["source"] == "user" and tools["web_fetch"]["per_minute"] == 2
    assert tools["read_file"] == {
        "name": "read_file",
        "source": "user",
        "shared": True,
        "per_minute": 5,
        "per_hour": 0,
    }
    assert tools["run_command"]["source"] == "settings"  # its own default comes before his "*"
    admin_id = await user_id_of(client, admin)
    mine = (await client.get(f"/admin/users/{admin_id}/tool-limits", headers=admin)).json()
    assert mine["every"]["source"] == "settings"

    # back to the defaults
    reset = (await client.delete(url, headers=admin)).json()
    assert reset["every"]["source"] == "settings" and all(
        t["source"] == "settings" for t in reset["tools"]
    )

    bad = {"tools": {"nao_existe": {"per_minute": 1, "per_hour": 1}}}
    r = await client.put(url, headers=admin, json=bad)
    assert r.status_code == 400 and "nao_existe" in r.json()["detail"]
    assert (
        await client.put(url, headers=admin, json={"every": {"per_minute": -1, "per_hour": 0}})
    ).status_code == 422
    nobody = f"/admin/users/{uuid.uuid4()}/tool-limits"
    assert (await client.get(nobody, headers=admin)).status_code == 404


def test_where_a_limit_comes_from():
    base = {"*": rates.Rate(30, 600), "web_fetch": rates.Rate(20, 300)}
    assert rates.resolve(base, {}, "x") == rates.Limit(rates.Rate(30, 600), "settings", True)
    assert rates.resolve(base, {}, "web_fetch").source == "settings"
    mine = {"*": rates.Rate(1, 1), "web_fetch": rates.Rate(2, 2)}
    assert rates.resolve(base, mine, "web_fetch") == rates.Limit(rates.Rate(2, 2), "user", False)
    assert rates.resolve(base, mine, "x") == rates.Limit(rates.Rate(1, 1), "user", True)


async def test_a_user_who_runs_a_tool_too_often_is_refused(settings, client, agent):
    auth = await signup(client)
    await make_admin()
    user_id = await user_id_of(client, auth)
    limits = {
        "every": {"per_minute": 0, "per_hour": 0},
        "tools": {"search_history": {"per_minute": 2, "per_hour": 0}},
    }
    await client.put(f"/admin/users/{user_id}/tool-limits", headers=auth, json=limits)
    chat_id = await new_chat(client, auth)
    agent["script"] = [
        {
            "tool_calls": [
                call("search_history", "c1", query="a"),
                call("search_history", "c2", query="b"),
            ]
        },
        {
            "tool_calls": [
                call("search_history", "c3", query="c"),
                call("remember", "c4", fact="Gosta de café"),
            ]
        },
        {"text": ["Feito."]},
    ]
    _, events = await ask(client, auth, chat_id, "Procura")
    tools = [(e["name"], e["status"]) for e in events if e["type"] == "tool"]
    assert tools == [
        ("search_history", "done"),
        ("search_history", "done"),
        ("search_history", "refused"),  # the third in a minute
        ("remember", "done"),  # 0: no limit
    ]
    refused = agent["stream"][-1]["history"][-2]["result"]
    assert refused["reason"] == "rate_limit" and "último minuto" in refused["error"]

    # an hour's limit, and the voice is held to it too
    await client.put(
        f"/admin/users/{user_id}/tool-limits",
        headers=auth,
        json={"every": {"per_minute": 0, "per_hour": 1}},
    )
    ctx = ToolContext(settings, uuid.UUID(user_id), uuid.UUID(chat_id), Channel.VOICE)
    got = await agent_voice.run(ctx, "search_history", {"query": "x"})
    assert got["reason"] == "rate_limit" and "última hora" in got["error"]
