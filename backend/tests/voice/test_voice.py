import datetime as dt
import json
from types import SimpleNamespace

from google.genai import errors
from pydantic import SecretStr

from src.voice import services as voice
from src.voice.schemas import VoiceTokenResponse
from tests.conftest import make_admin, signup


def fake_gemini(monkeypatch, seen: dict, fail: bool = False) -> None:
    class Tokens:
        async def create(self, config):
            if fail:
                raise errors.APIError(400, {"error": {"message": "modelo errado"}})
            seen["config"] = config
            return SimpleNamespace(name="auth_tokens/abc")

    class Client:
        def __init__(self, api_key, http_options):
            seen["key"] = api_key
            self.aio = SimpleNamespace(auth_tokens=Tokens())

    monkeypatch.setattr(voice.genai, "Client", Client)


async def test_stage_token_needs_a_key(stage_settings, client):
    assert (await client.post("/voice/token")).status_code == 501
    assert "voice" not in [o["kind"] for o in (await client.get("/config")).json()["orbs"]]


async def test_stage_token_locks_the_config(stage_settings, client, monkeypatch):
    stage_settings.gemini_api_key = SecretStr("server-key")
    seen: dict = {}
    fake_gemini(monkeypatch, seen)
    body = (await client.post("/voice/token")).json()
    assert body["token"] == "auth_tokens/abc"
    assert "server-key" not in json.dumps(body)  # the real key never reaches the browser
    assert seen["key"] == "server-key"
    cfg = seen["config"]
    assert cfg["uses"] == 1
    assert cfg["live_connect_constraints"]["model"] == stage_settings.voice_model
    live = cfg["live_connect_constraints"]["config"]
    assert live["system_instruction"].startswith("agent config")
    assert live["speech_config"]["language_code"] == "pt-PT"
    names = [t["name"] for t in live["tools"][0]["function_declarations"]]
    assert "open_path" in names and "end_conversation" in names
    assert {"title": "Voz", "kind": "voice"} in (await client.get("/config")).json()["orbs"]

    stage_settings.voice_name = "Kore"
    await client.post("/voice/token")
    speech = seen["config"]["live_connect_constraints"]["config"]["speech_config"]
    assert speech["voice_config"]["prebuilt_voice_config"]["voice_name"] == "Kore"

    fake_gemini(monkeypatch, seen, fail=True)
    r = await client.post("/voice/token")
    assert r.status_code == 502 and "modelo errado" in r.json()["detail"]


async def test_web_token_needs_login(settings, client):
    assert (await client.post("/voice/web-token")).status_code == 401
    auth = await signup(client)
    settings.gemini_api_key = None
    assert (await client.post("/voice/web-token", headers=auth)).status_code == 501


async def test_web_token_knows_the_conversation(settings, client, agent, monkeypatch):
    seen: dict = {}

    async def make_token(s, config):
        seen.update(config)
        return VoiceTokenResponse(token="t", model="m", expires=dt.datetime.now(dt.UTC))

    monkeypatch.setattr(voice, "make_token", make_token)
    settings.persona_file = settings.persona_file.with_name("nao-existe.md")
    auth = await signup(client)
    chat_id = (await client.post("/chats", headers=auth, json={})).json()["id"]
    await client.post(
        f"/chats/{chat_id}/messages", headers=auth, json={"content": "O meu gato chama-se Tico"}
    )

    assert (await client.post("/voice/web-token", headers=auth, json={})).status_code == 200
    assert "Ana Silva" in seen["system_instruction"] and "Tico" not in seen["system_instruction"]
    assert seen["system_instruction"].startswith("És o Jarvis")  # no persona file: the fallback
    await client.post("/voice/web-token", headers=auth, json={"chat_id": chat_id})
    assert "O meu gato chama-se Tico" in seen["system_instruction"]
    assert {"google_search": {}} in seen["tools"]

    rui = await signup(client, username="rui", email="rui@empresa.ao")
    r = await client.post("/voice/web-token", headers=rui, json={"chat_id": chat_id})
    assert r.status_code == 404


async def test_web_voice_tools_run_here(settings, client, agent, monkeypatch):
    seen: dict = {}

    async def make_token(s, config):
        seen.update(config)
        return VoiceTokenResponse(token="t", model="m", expires=dt.datetime.now(dt.UTC))

    monkeypatch.setattr(voice, "make_token", make_token)
    auth = await signup(client)
    await client.post("/me/memories", headers=auth, json={"content": "Prefere respostas curtas"})
    await make_admin()
    persona = {"content": "És o BAIO, o assistente do banco BAI.", "rules": "Sê breve."}
    await client.put("/admin/persona", headers=auth, json=persona)
    await client.post("/voice/web-token", headers=auth, json={})
    names = [d["name"] for d in seen["tools"][0]["function_declarations"]]
    from src.agents.tools import TOOLS

    # every tool of the text agent, the irreversible ones too (they ask by voice); those of
    # what the user hasn't connected (MCP, accounts) are not there, like in text
    shown = [t for t in TOOLS if not TOOLS[t].needs]
    assert names == ["end_conversation", *shown, "confirm_action"]
    assert names[1:4] == ["search_history", "remember", "forget"]
    remember = seen["tools"][0]["function_declarations"][2]
    assert remember["parameters"]["type"] == "OBJECT"
    assert "Sê breve." in seen["system_instruction"]
    assert "Prefere respostas curtas" in seen["system_instruction"]

    chat_id = (await client.post("/chats", headers=auth, json={})).json()["id"]
    r = await client.post(
        "/voice/tools",
        headers=auth,
        json={"name": "remember", "args": {"fact": "Vai a Benguela amanhã"}, "chat_id": chat_id},
    )
    assert r.json() == {"result": {"saved": "Vai a Benguela amanhã"}}
    r = await client.post(
        "/voice/tools", headers=auth, json={"name": "forget", "args": {"memory_id": "x"}}
    )
    assert r.json()["result"]["needs_confirmation"] is True  # asked, not run
    r = await client.post("/voice/tools", headers=auth, json={"name": "nada"})
    assert "error" in r.json()["result"]

    from sqlalchemy import select

    from src.agents.models import ToolCall
    from src.core.database import get_sessionmaker

    async with get_sessionmaker()() as db:
        calls = (await db.scalars(select(ToolCall).order_by(ToolCall.created_at))).all()
    assert [(c.tool_name, c.channel, c.status) for c in calls] == [
        ("remember", "voice", "done"),
        ("forget", "voice", "pending"),
        ("nada", "voice", "refused"),
    ]

    rui = await signup(client, username="rui", email="rui@empresa.ao")
    r = await client.post(
        "/voice/tools", headers=rui, json={"name": "remember", "chat_id": chat_id}
    )
    assert r.status_code == 404


async def test_web_voice_shares_the_text_context(settings, client, agent, monkeypatch):
    """The voice gets what the text agent gets (procedures, project) plus how to speak,
    and a slow tool is declared NON_BLOCKING and listed for the client."""
    import dataclasses

    from src.agents import tools as agent_tools
    from src.voice.prompts import VOICE_GUIDANCE

    seen: dict = {}

    async def make_token(s, config):
        seen.update(config)
        return VoiceTokenResponse(token="t", model="m", expires=dt.datetime.now(dt.UTC))

    monkeypatch.setattr(voice, "make_token", make_token)
    slow = dataclasses.replace(agent_tools.TOOLS["search_history"], slow=True)
    monkeypatch.setitem(agent_tools.TOOLS, "search_history", slow)
    auth = await signup(client)
    body = {
        "name": "Relatório semanal",
        "description": "Quando pedirem o relatório",
        "body": "1. Abrir o relatório e rever.",
    }
    assert (await client.post("/skills", headers=auth, json=body)).status_code == 201
    project = await client.post(
        "/projects", headers=auth, json={"name": "Crédito", "instructions": "Fala de crédito."}
    )
    chat_id = (
        await client.post("/chats", headers=auth, json={"project_id": project.json()["id"]})
    ).json()["id"]

    r = await client.post("/voice/web-token", headers=auth, json={"chat_id": chat_id})
    assert {"search_history", "pc_look", "pc_act", "pc_screenshot"} <= set(r.json()["slow"])
    assert "web_search" in r.json()["slow"]
    instruction = seen["system_instruction"]
    assert VOICE_GUIDANCE in instruction
    assert "## Procedimentos que conheces" in instruction and "relatorio-semanal" in instruction
    assert "Fala de crédito." in instruction
    declared = {d["name"]: d.get("behavior") for d in seen["tools"][0]["function_declarations"]}
    assert declared["search_history"] == "NON_BLOCKING" and declared["remember"] == "BLOCKING"


async def test_each_user_chooses_the_live_voice(settings, client, agent, monkeypatch):
    seen: dict = {}

    async def make_token(s, config):
        seen.update(config)
        return VoiceTokenResponse(token="t", model="m", expires=dt.datetime.now(dt.UTC))

    monkeypatch.setattr(voice, "make_token", make_token)
    auth = await signup(client)
    voices = (await client.get("/voice/voices", headers=auth)).json()
    assert {"id": "Charon", "style": "informativa", "jarvis": True} in voices
    assert len(voices) == 30 and sum(v["jarvis"] for v in voices) == 1

    def chosen() -> str | None:
        speech = seen["speech_config"]
        return speech.get("voice_config", {}).get("prebuilt_voice_config", {}).get("voice_name")

    settings.voice_name = ""
    await client.post("/voice/web-token", headers=auth, json={})
    assert chosen() is None  # nobody chose: the model's own

    r = await client.patch("/me/settings", headers=auth, json={"voice_name": "Charon"})
    assert r.json()["voice_name"] == "Charon"
    await client.post("/voice/web-token", headers=auth, json={})
    assert chosen() == "Charon"
    await client.post("/voice/token", headers=auth)
    assert chosen() == "Charon"  # the desktop's too

    bad = await client.patch("/me/settings", headers=auth, json={"voice_name": "Paul"})
    assert bad.status_code == 422

    settings.voice_name = "Kore"  # back to the server's
    await client.patch("/me/settings", headers=auth, json={"voice_name": ""})
    await client.post("/voice/web-token", headers=auth, json={})
    assert chosen() == "Kore"
