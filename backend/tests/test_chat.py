"""Accounts and conversations, against a real PostgreSQL (the jarvis_test database
of docker compose) and a fake Gemini. Skipped when the database isn't up."""

import datetime as dt
import json
import os

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import create_engine, text

from assistant import chat
from assistant.config import Settings, get_settings
from assistant.db import get_sessionmaker, migrate
from assistant.main import app

TEST_DB = os.environ.get(
    "ASSISTANT_TEST_DATABASE_URL", "postgresql+psycopg://jarvis:jarvis@127.0.0.1:5433/jarvis_test"
)


@pytest.fixture(scope="module")
def database():
    try:
        create_engine(TEST_DB).connect().close()
    except Exception:
        pytest.skip("sem PostgreSQL de teste (docker compose up -d)")
    os.environ["ASSISTANT_DATABASE_URL"] = TEST_DB
    get_settings.cache_clear()
    get_sessionmaker.cache_clear()
    migrate()
    yield
    del os.environ["ASSISTANT_DATABASE_URL"]
    get_settings.cache_clear()
    get_sessionmaker.cache_clear()


@pytest.fixture
def settings(database, monkeypatch):
    with get_sessionmaker()() as db:
        db.execute(text("TRUNCATE users CASCADE"))
        db.commit()
    s = Settings(
        database_url=TEST_DB,
        chat_provider="gemini",
        gemini_api_key=SecretStr("fake"),
        deepseek_api_key=None,
        jwt_secret=SecretStr("test-secret-test-secret-test-secret"),
        chat_fold_after=4,
        chat_keep_recent=2,
    )
    app.dependency_overrides[get_settings] = lambda: s
    yield s
    app.dependency_overrides.clear()


@pytest.fixture
def gemini(monkeypatch):
    """The fake model: records what it was asked, answers in two pieces."""
    calls: dict = {"stream": [], "complete": []}

    def stream_answer(settings, system, history, info):
        calls["stream"].append({"system": system, "history": history})
        info["sources"] = [{"title": "Exemplo", "url": "https://example.com"}]
        info["tokens"] = 42
        yield "Olá, "
        yield "**Ana**."

    def complete(settings, prompt):
        calls["complete"].append(prompt)
        return "Resumo dos factos" if "resumo" in prompt else "«Saudação inicial»"

    monkeypatch.setattr(chat, "stream_answer", stream_answer)
    monkeypatch.setattr(chat, "complete", complete)
    return calls


def signup(client: TestClient, username="ana", email="ana@empresa.ao") -> dict:
    r = client.post(
        "/auth/signup",
        json={
            "username": username,
            "email": email,
            "full_name": "Ana Silva",
            "password": "segredo123",
        },
    )
    assert r.status_code == 201, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def events(body: str) -> list[dict]:
    return [json.loads(line[6:]) for line in body.splitlines() if line.startswith("data: ")]


def test_accounts(settings):
    client = TestClient(app)
    auth = signup(client, username="Ana")
    assert client.get("/auth/me", headers=auth).json()["username"] == "ana"
    assert client.get("/auth/me").status_code == 401
    assert client.get("/auth/me", headers={"Authorization": "Bearer lixo"}).status_code == 401

    # duplicates, by username and by email
    r = client.post(
        "/auth/signup",
        json={
            "username": "ana",
            "email": "x@empresa.ao",
            "full_name": "A",
            "password": "segredo123",
        },
    )
    assert r.status_code == 409
    r = client.post(
        "/auth/signup",
        json={
            "username": "ana2",
            "email": "ANA@empresa.ao",
            "full_name": "A",
            "password": "segredo123",
        },
    )
    assert r.status_code == 409

    # login by username or email; wrong password
    for login in ["ana", "Ana@Empresa.ao"]:
        r = client.post("/auth/token", json={"username": login, "password": "segredo123"})
        assert r.status_code == 200
    assert client.post("/auth/token", json={"username": "ana", "password": "x"}).status_code == 401

    # change password
    r = client.put(
        "/auth/me/password", headers=auth, json={"password": "x", "new_password": "novo12345"}
    )
    assert r.status_code == 400
    r = client.put(
        "/auth/me/password",
        headers=auth,
        json={"password": "segredo123", "new_password": "novo12345"},
    )
    assert r.status_code == 204
    assert (
        client.post("/auth/token", json={"username": "ana", "password": "novo12345"}).status_code
        == 200
    )

    # a deactivated account: no login, and its token stops working
    with get_sessionmaker()() as db:
        db.execute(text("UPDATE users SET is_active = false"))
        db.commit()
    assert (
        client.post("/auth/token", json={"username": "ana", "password": "novo12345"}).status_code
        == 403
    )
    assert client.get("/auth/me", headers=auth).status_code == 401


def test_signup_rules(settings):
    client = TestClient(app)
    settings.signup_domains = ["empresa.ao"]
    r = client.post(
        "/auth/signup",
        json={
            "username": "rui",
            "email": "rui@gmail.com",
            "full_name": "Rui",
            "password": "segredo123",
        },
    )
    assert r.status_code == 403
    signup(client, username="rui", email="rui@empresa.ao")
    settings.allow_signup = False
    r = client.post(
        "/auth/signup",
        json={
            "username": "eva",
            "email": "eva@empresa.ao",
            "full_name": "Eva",
            "password": "segredo123",
        },
    )
    assert r.status_code == 403


def test_conversation(settings, gemini):
    client = TestClient(app)
    auth = signup(client)
    chat_id = client.post("/chats", headers=auth, json={}).json()["id"]

    r = client.post(f"/chats/{chat_id}/messages", headers=auth, json={"content": "Olá"})
    assert r.headers["content-type"].startswith("text/event-stream")
    assert "no-transform" in r.headers["cache-control"]  # never gzipped by a proxy: it must flow
    got = events(r.text)
    assert [e["text"] for e in got if e["type"] == "delta"] == ["Olá, ", "**Ana**."]
    done = got[-1]
    assert done["type"] == "done"
    assert done["title"] == "Saudação inicial"  # the model's title, quotes stripped
    assert done["message"]["content"] == "Olá, **Ana**."
    assert done["message"]["tokens"] == 42
    assert done["message"]["model"] == settings.chat_model

    # the model got the persona, who is asking, and the question
    first = gemini["stream"][0]
    assert "Jarvis" in first["system"] and "Ana Silva" in first["system"]
    assert first["history"] == [{"role": "user", "text": "Olá"}]

    messages = client.get(f"/chats/{chat_id}/messages", headers=auth).json()
    assert [(m["role"], m["content"]) for m in messages] == [
        ("user", "Olá"),
        ("assistant", "Olá, **Ana**."),
    ]
    assert messages[1]["sources"] == [{"title": "Exemplo", "url": "https://example.com"}]

    # the second question goes with the history; the title isn't redone
    client.post(f"/chats/{chat_id}/messages", headers=auth, json={"content": "E agora?"})
    assert [m["role"] for m in gemini["stream"][1]["history"]] == ["user", "model", "user"]
    assert len(gemini["complete"]) == 1

    # rename, pin, list, delete
    r = client.patch(f"/chats/{chat_id}", headers=auth, json={"title": "Outro", "pinned": True})
    assert (r.json()["title"], r.json()["pinned"]) == ("Outro", True)
    assert [c["id"] for c in client.get("/chats", headers=auth).json()] == [chat_id]
    assert client.delete(f"/chats/{chat_id}", headers=auth).status_code == 204
    assert client.get(f"/chats/{chat_id}", headers=auth).status_code == 404


def test_long_conversation_is_summarised(settings, gemini):
    client = TestClient(app)
    auth = signup(client)
    chat_id = client.post("/chats", headers=auth, json={}).json()["id"]
    for i in range(3):
        client.post(f"/chats/{chat_id}/messages", headers=auth, json={"content": f"pergunta {i}"})

    # 6 messages > fold_after 4: the oldest 4 went into the summary, 2 kept as they are
    client.post(f"/chats/{chat_id}/messages", headers=auth, json={"content": "pergunta 3"})
    last = gemini["stream"][-1]
    assert "Resumo dos factos" in last["system"]
    assert [h["text"] for h in last["history"]] == ["pergunta 2", "Olá, **Ana**.", "pergunta 3"]


def test_chats_are_private(settings, gemini):
    client = TestClient(app)
    ana = signup(client)
    rui = signup(client, username="rui", email="rui@empresa.ao")
    chat_id = client.post("/chats", headers=ana, json={}).json()["id"]
    assert client.get(f"/chats/{chat_id}", headers=rui).status_code == 404
    assert client.get(f"/chats/{chat_id}/messages", headers=rui).status_code == 404
    r = client.post(f"/chats/{chat_id}/messages", headers=rui, json={"content": "olá"})
    assert r.status_code == 404
    assert client.get("/chats", headers=rui).json() == []


def test_no_gemini_key(settings):
    client = TestClient(app)
    auth = signup(client)
    settings.gemini_api_key = None
    chat_id = client.post("/chats", headers=auth, json={}).json()["id"]
    r = client.post(f"/chats/{chat_id}/messages", headers=auth, json={"content": "olá"})
    assert r.status_code == 501


def test_provider_choice():
    s = Settings(chat_provider="auto", gemini_api_key=SecretStr("g"), deepseek_api_key=None)
    assert chat.provider(s) == "gemini" and chat.model_name(s) == s.chat_model
    s.deepseek_api_key = SecretStr("d")
    assert chat.provider(s) == "deepseek" and chat.model_name(s) == s.deepseek_model
    s.chat_provider = "gemini"
    assert chat.provider(s) == "gemini"


def test_deepseek_stream(monkeypatch):
    """The reasoning is skipped, the answer comes in pieces, the tokens at the end."""
    lines = [
        'data: {"choices":[{"delta":{"content":null,"reasoning_content":"hmm"}}]}',
        'data: {"choices":[{"delta":{"content":"Olá"}}]}',
        "",
        'data: {"choices":[{"delta":{"content":", Ana."}}]}',
        'data: {"choices":[],"usage":{"total_tokens":7}}',
        "data: [DONE]",
    ]
    sent = {}

    class FakeResponse:
        is_error = False

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def iter_lines(self):
            return iter(lines)

    def fake_stream(method, url, json, headers, timeout):
        sent.update(url=url, body=json, auth=headers["Authorization"])
        return FakeResponse()

    monkeypatch.setattr(chat.httpx, "stream", fake_stream)
    s = Settings(chat_provider="deepseek", deepseek_api_key=SecretStr("k"))
    info: dict = {}
    pieces = list(
        chat.stream_answer(
            s, "persona", [{"role": "user", "text": "olá"}, {"role": "model", "text": "x"}], info
        )
    )
    assert pieces == ["Olá", ", Ana."]
    assert info["tokens"] == 7
    assert sent["url"] == "https://api.deepseek.com/chat/completions"
    assert sent["auth"] == "Bearer k"
    assert [m["role"] for m in sent["body"]["messages"]] == ["system", "user", "assistant"]


def test_models(settings):
    client = TestClient(app)
    auth = signup(client)
    models = client.get("/chats/models", headers=auth).json()
    assert models[0] == {
        "id": "gemini-3.8-flash",
        "name": "Gemini 3.8 Flash",
        "description": "Com pesquisa na web",
        "available": True,
    }
    assert [m["available"] for m in models] == [True, False, False]
    assert client.get("/chats/models").status_code == 401


def test_web_voice_token_needs_login(settings):
    client = TestClient(app)
    assert client.post("/voice/web-token").status_code == 401
    auth = signup(client)
    settings.gemini_api_key = None
    assert client.post("/voice/web-token", headers=auth).status_code == 501


def test_voice_turns_are_saved(settings, gemini):
    client = TestClient(app)
    auth = signup(client)
    chat_id = client.post("/chats", headers=auth, json={}).json()["id"]

    r = client.post(
        f"/chats/{chat_id}/voice",
        headers=auth,
        json={"user": "Que horas são?", "assistant": "São três."},
    )
    assert r.status_code == 201
    body = r.json()
    assert body["title"] == "Saudação inicial"  # the first turn names the conversation
    assert [(m["role"], m["voice"], m["model"]) for m in body["messages"]] == [
        ("user", True, None),
        ("assistant", True, settings.voice_model),
    ]

    # the assistant can speak unasked (empty user); typed messages carry on after
    client.post(
        f"/chats/{chat_id}/voice",
        headers=auth,
        json={"user": "", "assistant": "Mais alguma coisa?"},
    )
    client.post(f"/chats/{chat_id}/messages", headers=auth, json={"content": "Escrito"})
    messages = client.get(f"/chats/{chat_id}/messages", headers=auth).json()
    assert [(m["role"], m["voice"]) for m in messages] == [
        ("user", True),
        ("assistant", True),
        ("assistant", True),
        ("user", False),
        ("assistant", False),
    ]
    # ...and the text model got the voice turns as history
    assert [h["text"] for h in gemini["stream"][-1]["history"]][:2] == [
        "Que horas são?",
        "São três.",
    ]

    rui = signup(client, username="rui", email="rui@empresa.ao")
    r = client.post(f"/chats/{chat_id}/voice", headers=rui, json={"user": "x", "assistant": "y"})
    assert r.status_code == 404


def test_web_voice_token_knows_the_conversation(settings, gemini, monkeypatch):
    from assistant import voice

    seen = {}
    monkeypatch.setattr(
        voice,
        "make_token",
        lambda s, config: (
            seen.update(config)
            or voice.Token(token="t", model="m", expires=dt.datetime.now(dt.UTC))
        ),
    )
    client = TestClient(app)
    auth = signup(client)
    chat_id = client.post("/chats", headers=auth, json={}).json()["id"]
    client.post(
        f"/chats/{chat_id}/messages", headers=auth, json={"content": "O meu gato chama-se Tico"}
    )

    assert client.post("/voice/web-token", headers=auth, json={}).status_code == 200
    assert "Ana Silva" in seen["system_instruction"] and "Tico" not in seen["system_instruction"]
    client.post("/voice/web-token", headers=auth, json={"chat_id": chat_id})
    assert "O meu gato chama-se Tico" in seen["system_instruction"]
    assert {"google_search": {}} in seen["tools"]
