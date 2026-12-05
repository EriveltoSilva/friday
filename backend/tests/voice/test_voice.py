import datetime as dt
import json
from types import SimpleNamespace

from google.genai import errors
from pydantic import SecretStr

from src.voice import services as voice
from src.voice.schemas import VoiceTokenResponse
from tests.conftest import signup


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
