"""/health/ready and the doctor: database, migrations, keys, worker and relay."""

import datetime as dt
import uuid

from src import health
from src.core.database import get_sessionmaker, utcnow
from src.devices import relay
from src.jobs import queue
from src.jobs.models import Job
from tests.conftest import signup


def _alive(monkeypatch):
    monkeypatch.setattr(queue, "last_tick", utcnow())
    monkeypatch.setattr(relay, "listening", True)


async def test_ready_when_everything_is_up(settings, client, monkeypatch):
    _alive(monkeypatch)
    r = await client.get("http://test/health/ready")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["ok"] is True
    assert list(body["checks"]) == list(health.CHECKS)
    assert body["checks"]["models"] == {"ok": True, "providers": ["gemini"]}
    assert "fake" not in r.text  # the key itself never shows
    assert body["checks"]["migrations"]["revision"]


async def test_not_ready_says_why(settings, client, monkeypatch):
    settings.gemini_api_key = None
    monkeypatch.setattr(queue, "last_tick", utcnow() - dt.timedelta(hours=1))
    monkeypatch.setattr(relay, "listening", False)
    r = await client.get("http://test/health/ready")
    assert r.status_code == 503
    checks = r.json()["checks"]
    assert not checks["models"]["ok"] and "GEMINI_API_KEY" in checks["models"]["detail"]
    assert not checks["worker"]["ok"] and "não bate" in checks["worker"]["detail"]
    assert not checks["relay"]["ok"]
    assert checks["database"]["ok"] and checks["migrations"]["ok"]


async def test_overdue_jobs_mean_no_worker(settings, client, monkeypatch):
    _alive(monkeypatch)
    user_id = uuid.UUID((await client.get("/auth/me", headers=await signup(client))).json()["id"])
    async with get_sessionmaker()() as db:
        db.add(
            Job(
                user_id=user_id,
                kind="agent",
                ref_id=uuid.uuid4(),
                run_after=utcnow() - dt.timedelta(minutes=10),
            )
        )
        await db.commit()
    worker = (await health.ready(settings))["checks"]["worker"]
    assert worker["ok"] is False and worker["overdue"] == 1


async def test_migrations_behind(settings, monkeypatch):
    monkeypatch.setattr(health, "_heads", lambda: {"not-yet"})
    check = (await health.ready(settings))["checks"]["migrations"]
    assert check["ok"] is False and check["head"] == ["not-yet"]


async def test_worker_switched_off_and_the_console(settings, monkeypatch):
    settings.worker_enabled = False
    monkeypatch.setattr(relay, "listening", False)
    report = await health.ready(settings)
    assert (
        report["checks"]["worker"]["ok"] and "desligado" in report["checks"]["worker"]["heartbeat"]
    )
    # the console's own process sees neither the server's worker nor its relay
    console = await health.ready(settings, here=False)
    assert console["ok"] is True
    assert "noutro processo" in console["checks"]["relay"]["detail"]
    assert "noutro processo" in console["checks"]["worker"]["heartbeat"]


async def test_no_database(settings, monkeypatch):
    _alive(monkeypatch)

    def broken():
        raise OSError("refused")

    monkeypatch.setattr(health, "get_sessionmaker", broken)
    report = await health.ready(settings)
    assert report["ok"] is False
    for name in ("database", "migrations", "worker"):
        assert "base de dados (OSError)" in report["checks"][name]["detail"]
    assert report["checks"]["models"]["ok"]


async def test_tick_beats(settings):
    before = utcnow()
    await queue.tick(settings)
    assert queue.last_tick >= before
