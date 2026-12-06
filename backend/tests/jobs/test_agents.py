"""J11/J12: background agents on the worker, with the fake model."""

import datetime as dt
import uuid

import pytest

from src.agents.policy import decide
from src.agents.prompts import DELEGATE
from src.agents.tools import TOOLS, ToolContext
from src.core.config import get_settings
from src.core.database import get_sessionmaker, utcnow
from src.jobs import crew, news, queue, services
from src.jobs.enums import JobKind, JobStatus
from src.jobs.models import BackgroundAgent, Job
from src.main import app
from tests.agents.test_loop import ask, call
from tests.conftest import signup


@pytest.fixture
async def s(settings, tmp_path):
    s = settings.model_copy(update={"workspace_dir": tmp_path / "ws"})
    app.dependency_overrides[get_settings] = lambda: s
    return s


async def start(client, auth) -> str:
    return (await client.post("/chats", headers=auth, json={})).json()["id"]


async def test_an_agent_works_asks_and_reports(s, client, agent):
    auth = await signup(client)
    chat_id = await start(client, auth)
    brief = {
        "type": "builder",
        "title": "Página do crédito",
        "brief": "faz index.html",
        "review": False,
    }
    agent["script"] = [{"tool_calls": [call("send_agent", **brief)]}]
    r, events = await ask(client, auth, chat_id, "Faz-me uma página sobre crédito, à parte")
    assert any(e.get("name") == "send_agent" and e["status"] == "done" for e in events)
    assert DELEGATE["ask"] in agent["stream"][0]["system"]
    listed = (await client.get(f"/agents?chat_id={chat_id}", headers=auth)).json()
    assert [a["status"] for a in listed] == ["queued"]
    agent_id = listed[0]["id"]
    # its own conversation is never listed
    assert [c["id"] for c in (await client.get("/chats", headers=auth)).json()] == [chat_id]

    # the agent writes a file, then wants to delete one: it stops and asks
    agent["script"] = [
        {  # what it says on the way is no report
            "text": ["Let me write the page first."],
            "tool_calls": [call("write_file", path="index.html", content="<h1>Crédito</h1>")],
        },
        {"tool_calls": [call("run_command", "c2", command="rm velho.txt")]},
    ]
    await queue.tick(s, wait=True)
    seen = agent["stream"][-1]
    assert "construtor" in seen["system"]
    assert "Faz-me uma página sobre crédito" in seen["history"][0]["text"]
    assert {t["name"] for t in seen["tools"]} == set(crew.CREW["builder"].tools)
    one = (await client.get(f"/agents/{agent_id}", headers=auth)).json()
    assert one["status"] == "waiting" and "rm velho.txt" in one["pending"]["label"]
    messages = (await client.get(f"/chats/{chat_id}/messages", headers=auth)).json()
    assert "precisa do teu sim" in messages[-1]["content"]
    notes = (await client.get("/notifications", headers=auth)).json()
    assert "precisa do teu sim" in notes[0]["title"] and notes[0]["read_at"] is None

    # the user says something and answers no: it carries on without it, then reports
    r = await client.post(f"/agents/{agent_id}/tell", headers=auth, json={"message": "azul"})
    assert r.status_code == 200
    r = await client.post(f"/agents/{agent_id}/answer", headers=auth, json={"approve": False})
    assert r.json()["status"] == "queued"
    again = await client.post(f"/agents/{agent_id}/answer", headers=auth, json={"approve": True})
    assert again.status_code == 400
    agent["script"] = [{"text": ["Fiz a página ", "index.html."]}]
    await queue.tick(s, wait=True)
    last = agent["stream"][-1]["history"]
    assert any(h.get("text") == "Nota do utilizador: azul" for h in last)
    assert any(h["role"] == "tool" and "recusou" in str(h["result"]) for h in last)
    one = (await client.get(f"/agents/{agent_id}", headers=auth)).json()
    assert one["status"] == "done" and one["report"].startswith("Fiz a página index.html.")
    assert "Let me" not in one["report"]
    assert "Verificação das páginas" in one["report"]  # a bare <h1> is no complete page
    assert one["files"] == [{"path": "index.html", "bytes": 17}]
    messages = (await client.get(f"/chats/{chat_id}/messages", headers=auth)).json()
    assert "terminou" in messages[-1]["content"] and "index.html" in messages[-1]["content"]

    page = await client.get(f"/agents/{agent_id}/files/index.html", headers=auth)
    assert page.text == "<h1>Crédito</h1>" and "attachment" in page.headers["content-disposition"]
    assert (await client.get(f"/agents/{agent_id}/files/nada", headers=auth)).status_code == 404
    assert (await client.get(f"/agents/{agent_id}/zip", headers=auth)).content[:2] == b"PK"
    assert (await client.get(f"/agents/{uuid.uuid4()}", headers=auth)).status_code == 404

    nid = (await client.get("/notifications", headers=auth)).json()[0]["id"]
    assert (await client.post(f"/notifications/{nid}/read", headers=auth)).status_code == 204
    assert (await client.post("/notifications/read", headers=auth)).status_code == 204
    notes = (await client.get("/notifications", headers=auth)).json()
    assert all(n["read_at"] for n in notes)

    # told after it finished: it carries on from its report
    await client.post(f"/agents/{agent_id}/tell", headers=auth, json={"message": "e em inglês"})
    agent["script"] = [{"text": ["Feito em inglês."]}]
    await queue.tick(s, wait=True)
    assert "e em inglês" in agent["stream"][-1]["history"][0]["text"]
    one = (await client.get(f"/agents/{agent_id}", headers=auth)).json()
    assert one["report"].startswith("Feito em inglês.")


async def test_a_reviewer_checks_before_delivery(s, client, agent):
    auth = await signup(client)
    chat_id = await start(client, auth)
    user_id = uuid.UUID((await client.get("/auth/me", headers=auth)).json()["id"])
    ctx = ToolContext(s, user_id, uuid.UUID(chat_id))
    out = await TOOLS["send_agent"].run(
        ctx, {"type": "writer", "title": "Relatório", "brief": "escreve", "review": True}
    )
    agent["script"] = [{"text": ["Escrevi."]}]
    await queue.tick(s, wait=True)
    listed = (await client.get(f"/agents?chat_id={chat_id}", headers=auth)).json()
    parent = next(a for a in listed if a["title"] == "Relatório")
    assert parent["status"] == "running" and "revisor" in parent["progress"]
    agent["script"] = [{"text": ["Está bom."]}]
    await queue.tick(s, wait=True)
    assert "Revê o trabalho" in agent["stream"][-1]["history"][0]["text"]
    assert "revisor" in agent["stream"][-1]["system"]
    agents = (await client.get(f"/agents?chat_id={chat_id}", headers=auth)).json()
    by_title = {a["title"]: a for a in agents}
    assert by_title["Relatório"]["status"] == "done"
    assert by_title["Revisão: Relatório"]["parent_id"] == by_title["Relatório"]["id"]
    messages = (await client.get(f"/chats/{chat_id}/messages", headers=auth)).json()
    assert "**Revisão:** Está bom." in messages[-1]["content"]
    assert out["agent"] == by_title["Relatório"]["id"][:8]

    # a reviewer that fails still delivers the work
    await TOOLS["send_agent"].run(
        ctx, {"type": "writer", "title": "Outro", "brief": "escreve", "review": True}
    )
    agent["script"] = [{"text": ["Escrevi outro."]}]
    await queue.tick(s, wait=True)

    async def broken(*a, **k):
        raise RuntimeError("caiu")
        yield  # pragma: no cover

    from src.agents import runtime

    real = runtime.stream_answer
    runtime.stream_answer = broken
    try:
        await queue.tick(s, wait=True)
    finally:
        runtime.stream_answer = real
    messages = (await client.get(f"/chats/{chat_id}/messages", headers=auth)).json()
    assert "a revisão não se fez" in messages[-1]["content"]


async def test_the_tools_and_their_limits(s, client, agent, monkeypatch):
    auth = await signup(client)
    chat_id = await start(client, auth)
    user_id = uuid.UUID((await client.get("/auth/me", headers=auth)).json()["id"])
    ctx = ToolContext(s, user_id, uuid.UUID(chat_id))
    run = lambda tool, **a: TOOLS[tool].run(ctx, a)  # noqa: E731

    assert "tipo" in (await run("send_agent", type="reviewer", title="x", brief="y"))["error"]
    assert "título" in (await run("send_agent", type="scout", title="", brief="y"))["error"]
    as_agent = ToolContext(s, user_id, None, agent_id=uuid.uuid4())
    assert "não manda" in (await TOOLS["send_agent"].run(as_agent, {}))["error"]

    one = await run("send_agent", type="scout", title="Notícias", brief="procura")
    await run("send_agent", type="scout", title="Notícias de ontem", brief="procura")
    monkeypatch.setattr(s, "agents_per_user", 2)
    assert "já tens 2" in (await run("send_agent", type="scout", title="c", brief="d"))["error"]

    assert len((await run("list_agents"))["agents"]) == 2
    assert (await run("agent_report", agent=one["agent"]))["title"] == "Notícias"
    assert "mais do que um" in (await run("agent_report", agent="notícias"))["error"]
    assert (await run("agent_report", agent="ontem"))["title"] == "Notícias de ontem"
    assert "não encontrei" in (await run("agent_report", agent="zzz"))["error"]
    assert "qual agente" in (await run("agent_report", agent=""))["error"]
    assert "o que lhe dizer" in (await run("tell_agent", agent="ontem", message=" "))["error"]
    assert "antes do próximo" in (await run("tell_agent", agent="ontem", message="só hoje"))["note"]

    # the yes is the user's: a card, never the model alone
    answer = TOOLS["answer_agent"]
    assert decide(answer, {"agent": "x", "approve": True}).unskippable
    assert decide(answer, {"agent": "x", "approve": False}).level == "safe"
    assert "confirmação" in (await run("answer_agent", agent="ontem", approve=True))["error"]
    assert "não está à espera" in (await run("answer_agent", agent="ontem", approve=False))["error"]
    _, label = await answer.prepare(ctx, {"agent": "ontem", "approve": True})
    assert label == "Dizer sim ao agente «Notícias de ontem»: a ação que pediu"
    assert answer.label({"approve": False}) == "Não ao agente"

    # stopping one that hasn't started
    assert (await run("stop_agent", agent=one["agent"]))["status"] == "stopped"
    assert "já não estava" in (await run("stop_agent", agent=one["agent"]))["note"]
    r = await client.post(
        f"/agents/{(await client.get('/agents', headers=auth)).json()[0]['id']}/stop", headers=auth
    )
    assert r.json()["status"] == "stopped"
    await queue.tick(s, wait=True)  # stopped ones don't run
    assert all(c["model"] for c in agent["stream"]) and not agent["stream"]


async def test_a_waiting_agent_stopped_and_a_running_one(s, client, agent):
    auth = await signup(client)
    user_id = uuid.UUID((await client.get("/auth/me", headers=auth)).json()["id"])
    ctx = ToolContext(s, user_id, None)
    await TOOLS["send_agent"].run(ctx, {"type": "builder", "title": "Caixa", "brief": "corre"})
    agent["script"] = [{"tool_calls": [call("run_command", command="rm a")]}]
    await queue.tick(s, wait=True)
    assert (await TOOLS["stop_agent"].run(ctx, {"agent": "caixa"}))["status"] == "stopped"

    async with get_sessionmaker()() as db:
        out = await services.send(
            db, s, user_id, None, {"type": "scout", "title": "Longo", "brief": "x"}
        )
        found = await services.find(db, user_id, out["agent"])
        found.status = "running"
        await db.commit()
        assert "próximo passo" in (await services.stop(db, user_id, out["agent"]))["note"]


async def test_dead_jobs_are_recovered(s, client):
    auth = await signup(client)
    user_id = uuid.UUID((await client.get("/auth/me", headers=auth)).json()["id"])
    async with get_sessionmaker()() as db:
        agent = await services.create(db, s, user_id, None, "scout", "Velho", "x")
        await db.flush()
        job = Job(
            user_id=user_id, kind=JobKind.AGENT, ref_id=agent.id, status=JobStatus.RUNNING,
            started_at=utcnow() - dt.timedelta(hours=3),
        )  # fmt: skip
        db.add(job)
        agent.status = "running"
        await db.commit()
        weird = Job(user_id=user_id, kind="x", ref_id=agent.id)
        db.add(weird)
        await db.commit()
    assert await queue.recover(s) == 1
    await queue.tick(s, wait=True)
    async with get_sessionmaker()() as db:
        assert (await db.get(BackgroundAgent, agent.id)).error == "o servidor parou a meio"
        assert (await db.get(Job, weird.id)).status == JobStatus.FAILED


async def test_news_waits_for_a_calm_moment(s, client, agent, monkeypatch):
    auth = await signup(client)
    chat_id = await start(client, auth)
    user_id = uuid.UUID((await client.get("/auth/me", headers=auth)).json()["id"])
    async with get_sessionmaker()() as db:
        a = await services.create(db, s, user_id, uuid.UUID(chat_id), "scout", "N", "x")
        news.tell(db, a, "Novidade")
        orphan = await services.create(db, s, user_id, None, "scout", "O", "x")
        news.tell(db, orphan, "Sem conversa")
        await db.commit()
    from src.agents import runs

    run = await runs.start(s, uuid.UUID(chat_id), user_id, "m")  # an answer is being written
    assert await news.deliver() == 0
    await runs.finish(run.id, "done", {})
    assert await news.deliver() == 1


async def test_crew_choices(s, client):
    auth = await signup(client)
    r = await client.patch(
        "/me/settings", headers=auth,
        json={"crew": {"scout": {"effort": "high"}}, "delegate": "auto"},
    )  # fmt: skip
    assert r.json()["crew"]["scout"] == {"model": None, "effort": "high"}
    from src.identity.schemas import CrewChoice, SettingsResponse

    prefs = SettingsResponse(crew={"builder": CrewChoice(model="deepseek-chat")})
    keyed = s.model_copy(update={"crew_models": {"research": "gemini-2.5-pro"}})
    assert (await crew.choose(keyed, prefs, "scout", None))[1] == "medium"
    assert (await crew.choose(keyed, prefs, "tidier", None))[1] == "low"
    low = crew.limits_of(s, "low")
    assert low.agent_max_steps == 15 and low.agent_max_seconds == 300
    assert crew.member("nada") is None


async def test_resume_with_nothing_waiting_and_a_stop_mid_run(s, client, agent, monkeypatch):
    auth = await signup(client)
    chat_id = await start(client, auth)
    user_id = uuid.UUID((await client.get("/auth/me", headers=auth)).json()["id"])
    async with get_sessionmaker()() as db:
        a = await services.create(db, s, user_id, uuid.UUID(chat_id), "scout", "Sem nada", "x")
        await db.flush()
        a.status = "waiting"
        db.add(Job(user_id=user_id, kind=JobKind.RESUME, ref_id=a.id, payload={"approve": True}))
        await db.execute(Job.__table__.delete().where(Job.kind == JobKind.AGENT))
        await db.commit()
    await queue.tick(s, wait=True)
    async with get_sessionmaker()() as db:
        assert "já não estava" in (await db.get(BackgroundAgent, a.id)).error

    from src.agents import runs

    async def stop_now(run_id):
        return True

    monkeypatch.setattr(runs, "cancelled", stop_now)
    async with get_sessionmaker()() as db:
        b = await services.create(db, s, user_id, uuid.UUID(chat_id), "scout", "Parado", "x")
        await db.commit()
    await queue.tick(s, wait=True)
    async with get_sessionmaker()() as db:
        assert (await db.get(BackgroundAgent, b.id)).status == "stopped"
    messages = (await client.get(f"/chats/{chat_id}/messages", headers=auth)).json()
    assert messages[-1]["content"] == "Parei o agente «Parado»."


async def test_the_model_of_each_member(s, client):
    from src.identity.schemas import CrewChoice, SettingsResponse

    mine = SettingsResponse(crew={"scout": CrewChoice(model="gemini-3.8-flash", effort="low")})
    assert await crew.choose(s, mine, "scout", None) == ("gemini-3.8-flash", "low")
    # a model this server can't run (no key) falls back to the conversation's / the default
    gone = SettingsResponse(crew={"scout": CrewChoice(model="deepseek-flash")})
    assert (await crew.choose(s, gone, "scout", None))[0] == "gemini-3.8-flash"
    admin = s.model_copy(update={"crew_models": {"code": "gemini-3.8-flash"}})
    assert (await crew.choose(admin, SettingsResponse(), "builder", None))[0] == "gemini-3.8-flash"
