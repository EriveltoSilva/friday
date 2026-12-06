"""The app as a whole: start-up, health, and imports that must not loop."""

import subprocess
import sys
from pathlib import Path

import pytest
from pydantic import SecretStr
from sqlalchemy import select

from src import main
from src.core import database
from src.identity.models import User

BACKEND = Path(__file__).resolve().parents[1]


async def test_health(client):
    assert (await client.get("http://test/health")).json() == {"status": "ok"}


async def test_startup_migrates_and_creates_the_admin(settings, monkeypatch, tmp_path):
    settings.state_dir = tmp_path / "state"
    settings.admin_username, settings.admin_email = "Admin", "admin@empresa.ao"
    settings.admin_password = SecretStr("segredo123")
    monkeypatch.setattr(main, "get_settings", lambda: settings)
    for _ in range(2):  # the second start finds the admin already there
        async with main.lifespan(main.app):
            pass
    assert settings.state_dir.is_dir()
    async with database.get_sessionmaker()() as db:
        admins = (await db.scalars(select(User).where(User.role == "admin"))).all()
    assert [a.username for a in admins] == ["admin"]


@pytest.mark.parametrize(
    "module",
    [
        "src.main",
        "src.agents.runtime",
        "src.chats.services.chat_services",
        "src.chats.services.answer_services",
        "src.agents.loop",
        "src.agents.voice",
        "src.agents.tools.brief",
        "src.brief.services",
        "src.brief.schedule",
        "src.agents.tools",
        "src.agents.memory",
        "src.agents.services",
        "src.memories.services",
        "src.identity.services",
        "src.voice.services",
        "src.auth.services",
        "src.projects.services",
        "src.skills.services",
        "src.skills.screening",
        "src.agents.learning",
        "src.agents.limits",
        "src.agents.policy",
        "src.connections.services",
        "src.agents.tools.connections",
        "src.jobs.services",
        "src.jobs.queue",
        "src.jobs.schedule",
        "src.agents.tools.background",
        "src.agents.tools.scheduled",
        "src.agents.tools.build",
        "src.agents.pages",
        "src.core.database.models_registry",
        "src.core.security",
        "src.devices.routes",
        "src.agents.tools.pc",
        "src.chats.channels.services",
        "src.connectors.services",
        "src.connectors.sync",
        "src.agents.tools.mydata",
        "src.agents.discovery",
        "src.agents.quality",
        "src.agents.audit",
        "src.agents.evals",
    ],
)
def test_no_import_cycles(module: str):
    """Each entry module imported first, in a fresh interpreter (a cycle depends on order)."""
    r = subprocess.run(
        [sys.executable, "-c", f"import {module}"], cwd=BACKEND, capture_output=True, text=True
    )
    assert r.returncode == 0, r.stderr
