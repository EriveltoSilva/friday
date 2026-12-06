"""Shared fixtures.

API tests call the real app through httpx + ASGITransport. Those that need the
database use a real PostgreSQL (the jarvis_test database of docker compose, or
BAIO_TEST_DATABASE_URL), migrated once and emptied before each test; without it
they are skipped. The model is always fake (`agent`).
"""

import datetime as dt
import json
import os
from collections.abc import AsyncIterator, Iterator
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
import pytest
from pydantic import SecretStr
from sqlalchemy import create_engine, text

from src.agents import runtime
from src.core import database
from src.core.config import Settings, get_settings
from src.main import app

TEST_DB = os.environ.get(
    "BAIO_TEST_DATABASE_URL", "postgresql+psycopg://jarvis:jarvis@127.0.0.1:5433/jarvis_test"
)
API = "http://test/api/v1"


def _clear_caches() -> None:
    get_settings.cache_clear()
    database.get_engine.cache_clear()
    database.get_sessionmaker.cache_clear()


@pytest.fixture(scope="session")
async def migrated_db() -> AsyncIterator[None]:
    try:
        create_engine(TEST_DB).connect().close()
    except Exception:
        pytest.skip("sem PostgreSQL de teste (docker compose up -d)")
    os.environ["BAIO_DATABASE_URL"] = TEST_DB
    _clear_caches()
    database.migrate()
    yield
    await database.get_engine().dispose()
    del os.environ["BAIO_DATABASE_URL"]
    _clear_caches()


@pytest.fixture
async def settings(migrated_db, monkeypatch) -> AsyncIterator[Settings]:
    """Settings for a test with the database, which starts empty. No embeddings (the
    memory falls back to words), unless a test patches `runtime.embed`."""

    async def no_embedding(settings, text):
        return None

    monkeypatch.setattr(runtime, "embed", no_embedding)
    async with database.get_sessionmaker()() as db:
        await db.execute(
            text(
                "TRUNCATE tbl_users, tbl_provider_limits, tbl_device_messages, tbl_audit_log "
                "CASCADE"
            )
        )
        await db.commit()
    s = Settings(
        database_url=TEST_DB,
        chat_provider="gemini",
        gemini_api_key=SecretStr("fake"),
        deepseek_api_key=None,
        jwt_secret=SecretStr("test-secret-test-secret-test-secret"),
        allow_signup=True,
        signup_domains=[],
        chat_fold_after=4,
        chat_keep_recent=2,
    )
    app.dependency_overrides[get_settings] = lambda: s
    yield s
    app.dependency_overrides.clear()


@pytest.fixture
async def client() -> AsyncIterator[httpx.AsyncClient]:
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=API) as c:
        yield c


@pytest.fixture
def agent(monkeypatch) -> dict:
    """The fake model: records what it was asked, answers in two pieces.

    Tests script it: `agent["script"]` is a list of turns, each
    {"text": [pieces], "tool_calls": [{"id", "name", "args"}]}, used one per model call
    before the default answer. `agent["memory"]` is what the memory extraction gets.
    """
    calls: dict = {"stream": [], "complete": [], "script": [], "memory": "[]"}

    async def stream_answer(settings, model, system, history, info, tools=None):
        calls["stream"].append(
            {"model": model, "system": system, "history": history, "tools": tools}
        )
        info["sources"] = [{"title": "Exemplo", "url": "https://example.com"}]
        info["tokens"] = 42
        if calls["script"]:
            turn = calls["script"].pop(0)
            info["tool_calls"] = turn.get("tool_calls", [])
            for piece in turn.get("text", []):
                yield piece
            return
        yield "Olá, "
        yield "**Ana**."

    async def complete(settings, prompt):
        calls["complete"].append(prompt)
        if "memória de longo prazo" in prompt:
            return calls["memory"]
        return "Resumo dos factos" if "resumo" in prompt else "«Saudação inicial»"

    monkeypatch.setattr(runtime, "stream_answer", stream_answer)
    monkeypatch.setattr(runtime, "complete", complete)
    return calls


def skip_near_midnight() -> None:
    """For the tests that need "today" and "in a few minutes" at once (a meeting soon that is
    also in today's agenda): close to midnight in Luanda one of them is already tomorrow."""
    now = dt.datetime.now(ZoneInfo("Africa/Luanda"))
    minutes = now.hour * 60 + now.minute
    if minutes >= 23 * 60 + 45 or minutes < 15:
        pytest.skip("perto da meia-noite: «hoje» e «daqui a minutos» não cabem no mesmo dia")


async def signup(client: httpx.AsyncClient, username="ana", email="ana@empresa.ao") -> dict:
    """A new account; returns the headers that act as it."""
    r = await client.post(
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


def sse_events(body: str) -> list[dict]:
    return [json.loads(line[6:]) for line in body.splitlines() if line.startswith("data: ")]


@pytest.fixture
def workspace(tmp_path: Path) -> Path:
    """A small computer: notes, media, a state folder and a file outside them."""
    notes = tmp_path / "notes"
    (notes / "Guide").mkdir(parents=True)
    (notes / "Guide" / "Gestures.md").write_text("# Gestures")
    (notes / "Welcome.md").write_text("hello")
    (notes / "CLAUDE.md").write_text("agent config")
    (notes / ".hidden").mkdir()
    (notes / ".hidden" / "secret.md").write_text("no")

    media = tmp_path / "media"
    (media / "misc").mkdir(parents=True)
    (media / "misc" / "logo.png").write_bytes(b"\x89PNG")
    (media / "misc" / "notes.txt").write_text("not media")
    (media / "models").mkdir()
    (media / "models" / "README.md").write_text("drop .glb here")

    (tmp_path / "state").mkdir()
    (tmp_path / "outside.md").write_text("secret")
    return tmp_path


@pytest.fixture
def stage_settings(workspace: Path) -> Iterator[Settings]:
    from src.core.config import NotesFolder
    from src.core.security import get_current_user
    from src.identity.models import User
    from src.stage.services import board_services

    s = Settings(
        name="Jarvis",
        notes=[NotesFolder(title="Notes", path=workspace / "notes")],
        media_dir=workspace / "media",
        state_dir=workspace / "state",
        files_root=workspace,
        desktop_control=False,  # tests never touch the real mouse
        gemini_api_key=None,  # nor the real Gemini key in backend/.env
        persona_file=workspace / "notes" / "CLAUDE.md",
    )
    app.dependency_overrides[get_settings] = lambda: s
    # the stage's protected routes act as a user without a database
    app.dependency_overrides[get_current_user] = lambda: User(username="ana", role="user")
    board_services.commands.clear()
    yield s
    app.dependency_overrides.clear()


async def make_admin(username: str = "ana") -> None:
    from sqlalchemy import update

    from src.identity.models import User

    async with database.get_sessionmaker()() as db:
        await db.execute(update(User).where(User.username == username).values(role="admin"))
        await db.commit()
