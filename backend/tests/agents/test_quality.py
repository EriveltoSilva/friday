"""O9: 👍/👎 on answers, the admin's Qualidade tab (stats, runs, audit), the audit chain."""

import uuid

from sqlalchemy import delete, select, update

from src.agents import audit
from src.agents.models import AgentRun, AuditEntry, ModelUsage, ToolCall
from src.core.database import get_sessionmaker
from tests.agents.test_loop import ask, call, new_chat
from tests.conftest import make_admin, signup


async def _answer(client, auth, chat_id) -> dict:
    return (await client.get(f"/chats/{chat_id}/messages", headers=auth)).json()[-1]


async def test_rating_an_answer(settings, client, agent):
    auth = await signup(client)
    chat_id = await new_chat(client, auth)
    await ask(client, auth, chat_id, "Olá")
    answer = await _answer(client, auth, chat_id)
    assert answer["rating"] is None
    url = f"/chats/{chat_id}/messages/{answer['id']}/rating"

    r = await client.post(url, headers=auth, json={"rating": -1})
    assert r.status_code == 200 and r.json()["rating"] == -1
    async with get_sessionmaker()() as db:
        run = await db.scalar(select(AgentRun).where(AgentRun.chat_id == uuid.UUID(chat_id)))
        assert str(run.message_id) == answer["id"] and run.rating == -1
        assert run.outcome == "ok" and run.duration_ms is not None
    assert (await client.post(url, headers=auth, json={"rating": 0})).json()["rating"] is None
    assert (await client.post(url, headers=auth, json={"rating": 2})).status_code == 422

    question = (await client.get(f"/chats/{chat_id}/messages", headers=auth)).json()[0]
    bad = f"/chats/{chat_id}/messages/{question['id']}/rating"
    assert (await client.post(bad, headers=auth, json={"rating": 1})).status_code == 404
    rui = await signup(client, "rui", "rui@empresa.ao")
    assert (await client.post(url, headers=rui, json={"rating": 1})).status_code == 404


async def test_quality_tab(settings, client, agent, monkeypatch):
    import dataclasses

    from src.agents.tools import TOOLS

    async def boom(ctx, args):
        raise RuntimeError("partiu: chave sk-abcdefghijklmnop1234")

    monkeypatch.setitem(TOOLS, "weather", dataclasses.replace(TOOLS["weather"], run=boom))
    ana = await signup(client)
    await make_admin()
    rui = await signup(client, "rui", "rui@empresa.ao")
    assert (await client.get("/admin/quality", headers=rui)).status_code == 403

    chat_id = await new_chat(client, rui)
    agent["script"] = [
        {"tool_calls": [call("calculator", expression="2+2")]},
        {"tool_calls": [call("nao_existe", "c2"), call("weather", "c3", place="Luanda")]},
    ]
    await ask(client, rui, chat_id, "Quanto é 2+2? O meu email é rui@empresa.ao")
    answer = await _answer(client, rui, chat_id)
    await client.post(
        f"/chats/{chat_id}/messages/{answer['id']}/rating", headers=rui, json={"rating": 1}
    )
    await ask(client, rui, chat_id, "Outra")
    async with get_sessionmaker()() as db:
        run_id = await db.scalar(
            select(AgentRun.id).where(AgentRun.chat_id == uuid.UUID(chat_id), AgentRun.rating == 1)
        )
        db.add(ModelUsage(run_id=run_id, model="gemini-3.8-flash", tokens_in=9, first_ms=200))
        await db.commit()

    stats = (await client.get("/admin/quality?days=7", headers=ana)).json()
    assert (stats["runs"], stats["up"], stats["down"], stats["satisfaction"]) == (2, 1, 0, 1.0)
    tools = {t["tool"]: t for t in stats["tools"]}
    assert tools["calculator"]["calls"] == 1 and tools["calculator"]["error_rate"] == 0
    assert tools["nao_existe"]["refused"] == 1
    assert tools["weather"]["errors"] == 1 and tools["weather"]["error_rate"] == 1.0
    model = stats["models"][0]
    assert model["runs"] == 2 and model["ok"] == 2 and model["first_ms"] is not None

    runs = (await client.get("/admin/quality/runs", headers=ana)).json()
    assert len(runs) == 2 and runs[0]["user"] == "rui@empresa.ao"
    rated = (await client.get("/admin/quality/runs?rating=1", headers=ana)).json()
    assert [r["id"] for r in rated] == [str(run_id)] and rated[0]["tools"] == 3
    assert len((await client.get("/admin/quality/runs?rating=0", headers=ana)).json()) == 1
    assert (await client.get("/admin/quality/runs?outcome=error", headers=ana)).json() == []
    rui_id = (await client.get("/auth/me", headers=rui)).json()["id"]
    mine = (await client.get(f"/admin/quality/runs?user_id={rui_id}", headers=ana)).json()
    assert len(mine) == 2

    detail = (await client.get(f"/admin/quality/runs/{run_id}", headers=ana)).json()
    assert detail["sealed"] is True
    kinds = [(e["kind"], e["name"]) for e in detail["events"]]
    assert ("model", "gemini-3.8-flash") in kinds and ("tool", "calculator") in kinds
    failed = next(e for e in detail["events"] if e["name"] == "weather")
    assert failed["status"] == "error" and "sk-abc" not in str(failed)
    missing = await client.get(f"/admin/quality/runs/{uuid.uuid4()}", headers=ana)
    assert missing.status_code == 404

    check = (await client.get("/admin/quality/audit", headers=ana)).json()
    assert check["ok"] and check["entries"] >= 4 and check["entries"] == check["checked"]


async def test_audit_shows_changes(settings, client, agent):
    auth = await signup(client)
    chat_id = await new_chat(client, auth)
    agent["script"] = [{"tool_calls": [call("calculator", expression="1+1")]}]
    await ask(client, auth, chat_id, "Conta")
    await ask(client, auth, chat_id, "Outra")
    async with get_sessionmaker()() as db:
        assert (await audit.verify(db))["ok"]
        # a 👍 later is not a change
        await db.execute(update(AgentRun).values(rating=1))
        await db.commit()
        assert (await audit.verify(db))["ok"]

        # someone rewrites a tool call: seen
        await db.execute(update(ToolCall).values(arguments={"expression": "9+9"}))
        await db.commit()
        result = await audit.verify(db)
        assert not result["ok"] and result["modified"][0]["kind"] == "tool"

        # a link removed: the chain shows the gap
        first = await db.scalar(select(AuditEntry.seq).order_by(AuditEntry.seq).limit(1))
        await db.execute(delete(AuditEntry).where(AuditEntry.seq == first + 1))
        await db.commit()
        result = await audit.verify(db)
        assert any("apagados" in p["problem"] for p in result["chain"])

        # a link rewritten: its HMAC no longer matches
        await db.execute(update(AuditEntry).where(AuditEntry.seq == first).values(digest="0" * 64))
        await db.commit()
        result = await audit.verify(db)
        assert any("alterado" in p["problem"] for p in result["chain"])

        # an ended run with no link at all
        await db.execute(delete(AuditEntry))
        await db.commit()
        result = await audit.verify(db)
        assert {u["kind"] for u in result["unaudited"]} == {"run", "tool"}


async def test_audit_counts_removed_records(settings, client, agent):
    auth = await signup(client)
    chat_id = await new_chat(client, auth)
    await ask(client, auth, chat_id, "Olá")
    await client.delete(f"/chats/{chat_id}", headers=auth)  # its runs go with it
    async with get_sessionmaker()() as db:
        result = await audit.verify(db)
    assert result["ok"] and result["deleted"] == 1


async def test_a_run_set_back_to_running_is_a_change(settings, client, agent):
    auth = await signup(client)
    chat_id = await new_chat(client, auth)
    await ask(client, auth, chat_id, "Olá")
    async with get_sessionmaker()() as db:
        await db.execute(update(AgentRun).values(status="running"))
        await db.commit()
        result = await audit.verify(db)
    assert not result["ok"] and result["modified"][0]["kind"] == "run"


async def test_runs_from_before_the_audit_are_legacy(settings, client, agent):
    import datetime as dt

    auth = await signup(client)
    chat_id = await new_chat(client, auth)
    await ask(client, auth, chat_id, "Olá")
    async with get_sessionmaker()() as db:
        run = await db.scalar(select(AgentRun))
        old = dt.datetime(2026, 1, 1, tzinfo=dt.UTC)
        db.add(AgentRun(chat_id=run.chat_id, user_id=run.user_id, model="m", status="done",
                        started_at=old, ended_at=old))  # fmt: skip
        await db.commit()
        result = await audit.verify(db)
    assert result["ok"] and result["legacy"] == 1


def test_audit_key(monkeypatch):
    from pydantic import SecretStr

    from src.core.config import Settings

    base = Settings(jwt_secret=SecretStr("j" * 40))
    monkeypatch.setattr(audit, "get_settings", lambda: base.model_copy(update={"audit_key": None}))
    derived = audit._key()
    empty = base.model_copy(update={"audit_key": SecretStr("  ")})
    monkeypatch.setattr(audit, "get_settings", lambda: empty)
    assert audit._key() == derived
    own = base.model_copy(update={"audit_key": SecretStr("chave-da-auditoria")})
    monkeypatch.setattr(audit, "get_settings", lambda: own)
    assert audit._key() == b"chave-da-auditoria"
