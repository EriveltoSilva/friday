"""O9: procedures repeated across good runs, proposed once a night; regression questions."""

import datetime as dt
import json
import uuid

from sqlalchemy import select

from src.agents import discovery, evals, runtime
from src.agents.models import AgentRun, ToolCall
from src.chats.models import Chat, Message
from src.core.database import get_sessionmaker, utcnow
from src.jobs.models import Notification
from src.skills.models import SkillProposal
from tests.conftest import signup

A, B, C = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()


def test_sequences():
    runs = {
        A: ["my_inbox", "my_inbox", "draft_reply", "remind_me", "use_skill"],
        B: ["my_inbox", "draft_reply", "remind_me"],
        C: ["calculator", "my_inbox", "draft_reply", "remind_me", "my_inbox", "draft_reply"],
    }
    found = discovery.sequences(runs)
    # the longest first; its parts seen as often are not proposed apart
    assert found[0][0] == ("my_inbox", "draft_reply", "remind_me")
    assert sorted(found[0][1]) == sorted([A, B, C])
    assert len(found) == 1
    assert discovery.sequences({A: ["web_search"] * 5, B: ["web_search"] * 5}) == []
    assert discovery.signature(("a", "b")) != discovery.signature(("b", "a"))


def test_due(settings):
    luanda_2am = dt.datetime(2026, 12, 6, 1, 30, tzinfo=dt.UTC)  # UTC+1
    assert discovery.due(settings, luanda_2am, None)
    assert not discovery.due(settings, luanda_2am, dt.date(2026, 12, 6))
    assert not discovery.due(settings, luanda_2am + dt.timedelta(hours=2), None)
    settings.discovery_hour = -1
    assert not discovery.due(settings, luanda_2am, None)
    settings.discovery_hour = 2


async def _runs(user_id, tools, n, outcome="ok", rating=None, bad_tool=False):
    async with get_sessionmaker()() as db:
        chat = Chat(user_id=user_id, title="t")
        db.add(chat)
        await db.flush()
        for i in range(n):
            question = Message(
                chat_id=chat.id,
                seq=2 * i,
                role="user",
                content=f"Responde aos emails do Paulo paulo@banco.ao {i}",
            )
            answer = Message(chat_id=chat.id, seq=2 * i + 1, role="assistant", content="Feito")
            db.add_all([question, answer])
            await db.flush()
            run = AgentRun(chat_id=chat.id, user_id=user_id, model="m", status="done",
                           outcome=outcome, rating=rating, message_id=answer.id,
                           ended_at=utcnow())  # fmt: skip
            db.add(run)
            await db.flush()
            for j, name in enumerate(tools):
                status = "error" if bad_tool and j == 0 else "done"
                db.add(ToolCall(user_id=user_id, chat_id=chat.id, run_id=run.id, tool_name=name,
                                risk="read", arguments={"to": "paulo@banco.ao"}, status=status,
                                created_at=utcnow() + dt.timedelta(seconds=j)))  # fmt: skip
        await db.commit()


async def test_discover(settings, client, monkeypatch):
    auth = await signup(client)
    user_id = uuid.UUID((await client.get("/auth/me", headers=auth)).json()["id"])
    await _runs(user_id, ["my_inbox", "draft_reply", "remind_me"], 3)
    await _runs(user_id, ["web_search", "web_fetch"], 2)  # not enough
    await _runs(user_id, ["web_search", "web_fetch"], 3, rating=-1)  # 👎
    await _runs(user_id, ["web_search", "web_fetch"], 3, outcome="error")
    await _runs(user_id, ["calculator", "weather"], 3, bad_tool=True)  # a tool failed
    seen: list[str] = []

    async def complete(settings, prompt):
        seen.append(prompt)
        return json.dumps({"skill": {
            "name": "Responder a emails",
            "description": "Quando pedem para responder a emails e marcar o seguimento",
            "steps": "1. `my_inbox` para ler.\n2. `draft_reply`.\n3. `remind_me` para seguir.",
        }})  # fmt: skip

    monkeypatch.setattr(runtime, "complete", complete)
    assert await discovery.discover(settings) == 1
    assert len(seen) == 1 and "my_inbox → draft_reply → remind_me" in seen[0]
    assert "paulo@banco.ao" not in seen[0] and "Responde aos emails" in seen[0]
    async with get_sessionmaker()() as db:
        proposal = await db.scalar(select(SkillProposal))
        assert proposal.status == "pending" and proposal.kind == "new"
        assert proposal.signature == discovery.signature(("my_inbox", "draft_reply", "remind_me"))
        note = await db.scalar(select(Notification))
        assert "Responder a emails" in note.body
    pending = (await client.get("/skills/proposals", headers=auth)).json()
    assert [p["name"] for p in pending] == ["Responder a emails"]

    # never twice
    assert await discovery.discover(settings) == 0
    assert len(seen) == 1


async def test_discover_nothing_worth_it(settings, client, monkeypatch):
    auth = await signup(client)
    user_id = uuid.UUID((await client.get("/auth/me", headers=auth)).json()["id"])
    await _runs(user_id, ["my_agenda", "weather"], 3)
    calls = []

    async def complete(settings, prompt):
        calls.append(prompt)
        return '{"skill": null}'

    monkeypatch.setattr(runtime, "complete", complete)
    assert await discovery.discover(settings) == 0
    assert await discovery.discover(settings) == 0
    assert len(calls) == 1  # remembered as seen: not asked again

    async def broken(settings, prompt):
        raise RuntimeError("sem rede")

    await _runs(user_id, ["my_tasks", "complete_task"], 3)
    monkeypatch.setattr(runtime, "complete", broken)
    assert await discovery.discover(settings) == 0  # logged, tried again tomorrow

    await client.patch("/me/settings", headers=auth, json={"learn_skills": False})
    assert await discovery.discover_for(settings, user_id) == []
    assert await discovery.discover_for(settings, uuid.uuid4()) == []


# -- regression questions -------------------------------------------------------------


def test_score_and_compare():
    case = {"id": "x", "tools": ["weather"], "no_tools": ["web_search"]}
    assert evals.score(case, "", ["weather"]) == []
    assert "devia pedir weather" in evals.score(case, "", [])[0]
    assert any("não devia" in p for p in evals.score(case, "", ["weather", "web_search"]))
    said = {"id": "y", "contains": ["Conta"], "not_contains": ["openai"]}
    assert evals.score(said, "Uma conta bancária", []) == []
    assert len(evals.score(said, "Sou da OpenAI", [])) == 2
    before = {"cases": [{"id": "x", "ok": True}, {"id": "y", "ok": False}]}
    now = {"cases": [{"id": "x", "ok": False}, {"id": "y", "ok": False}]}
    assert evals.compare(now, before) == ["x"]
    assert evals.compare(now, None) == []
    assert len(evals.load()) >= 15


def test_runner(settings, monkeypatch, tmp_path, capsys):
    async def stream_answer(settings, model, system, history, info, tools=None):
        assert tools and "Ana" in system
        if "chover" in history[-1]["text"]:
            info["tool_calls"] = [{"id": "1", "name": "weather", "args": {}}]
            return
        if "falha" in history[-1]["text"]:
            raise RuntimeError("sem rede")
        yield "Olá!"

    monkeypatch.setattr(runtime, "stream_answer", stream_answer)
    cases = tmp_path / "cases.json"
    cases.write_text(json.dumps({"cases": [
        {"id": "tempo", "question": "Vai chover?", "tools": ["weather"]},
        {"id": "ola", "question": "Olá", "contains": ["olá"]},
        {"id": "falha", "question": "falha", "tools": ["weather"]},
    ]}))  # fmt: skip
    monkeypatch.setattr(evals, "CASES", cases)
    monkeypatch.setattr(evals, "RESULTS", tmp_path / "results")
    monkeypatch.setattr(evals.load, "__defaults__", (cases,))
    monkeypatch.setattr(evals.latest, "__defaults__", (tmp_path / "results",))
    monkeypatch.setattr(evals.save, "__defaults__", (tmp_path / "results",))

    assert evals.main(["--model", "fake/1"], settings) == 0
    out = capsys.readouterr().out
    assert "✓ tempo" in out and "✓ ola" in out and "✗ falha" in out and "2/3" in out
    saved = list((tmp_path / "results").glob("*-fake_1.json"))
    assert len(saved) == 1 and json.loads(saved[0].read_text())["passed"] == 2

    # the same model, a case that passed now fails: a regression
    cases.write_text(json.dumps({"cases": [
        {"id": "tempo", "question": "Olá", "tools": ["weather"]},
    ]}))  # fmt: skip
    assert evals.main(["--model", "fake/1", "--only", "tempo"], settings) == 1
    assert "Regressões desde a última vez: tempo" in capsys.readouterr().out
