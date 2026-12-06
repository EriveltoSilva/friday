"""J13: scheduled jobs, their times, their runs as agents, and the morning brief."""

import datetime as dt
import uuid
from zoneinfo import ZoneInfo

import pytest

from src.agents.tools import TOOLS, ToolContext
from src.core.database import get_sessionmaker
from src.jobs import queue, schedule
from src.jobs.models import Notification, ScheduledJob
from src.jobs.services import JobError
from tests.agents.test_loop import ask
from tests.conftest import signup
from tests.jobs.test_agents import s, start  # noqa: F401  (the fixture)

LUANDA = ZoneInfo("Africa/Luanda")
# Friday 4 December 2026, 10:30 in Luanda
NOW = dt.datetime(2026, 12, 4, 10, 30, tzinfo=LUANDA)


def at(spec: dict) -> str | None:
    t = schedule.next_run(spec, NOW, LUANDA)
    return t.astimezone(LUANDA).strftime("%a %d %H:%M") if t else None


@pytest.mark.parametrize(
    ("spec", "expected"),
    [
        ({"every": "day", "at": "08:00"}, "Sat 05 08:00"),
        ({"every": "day", "at": "11:00"}, "Fri 04 11:00"),
        ({"every": "weekday", "at": "08:00"}, "Mon 07 08:00"),
        ({"every": "week", "at": "09:00", "day": 2}, "Wed 09 09:00"),
        ({"every": "week", "at": "11:00", "day": 4}, "Fri 04 11:00"),
        ({"every": "hour", "at": "00:15"}, "Fri 04 11:15"),
        ({"every": "hour", "at": "00:45"}, "Fri 04 10:45"),
        ({"every": "month", "at": "08:00", "day": 31}, "Thu 31 08:00"),
        ({"every": "month", "at": "08:00", "day": 1}, "Fri 01 08:00"),
        ({"every": "once", "at": "09:00"}, "Sat 05 09:00"),
        ({"every": "once", "at": "09:00", "date": "2026-12-24"}, "Thu 24 09:00"),
        ({"every": "once", "at": "09:00", "date": "2026-12-01"}, None),
    ],
)
def test_next_run(spec, expected):
    assert at(spec) == expected


def test_parse_and_say():
    assert schedule.parse({"every": "weekday", "at": "8:00"}) == {"every": "weekday", "at": "08:00"}
    assert schedule.parse({"every": "week", "day": 3})["day"] == 3
    for bad in [
        {"every": "sometimes"}, {"every": "day", "at": "25:00"}, {"every": "week", "day": 9},
        {"every": "month", "day": "x"}, {"every": "once", "date": "amanhã"},
    ]:  # fmt: skip
        with pytest.raises(JobError):
            schedule.parse(bad)
    assert schedule.say({"every": "weekday", "at": "08:00"}) == "nos dias úteis às 08:00"
    assert schedule.say({"every": "week", "at": "09:00", "day": 0}) == "às segundas às 09:00"
    assert schedule.say({"every": "month", "at": "09:00", "day": 5}).startswith("no dia 5")
    assert schedule.say({"every": "once", "at": "09:00", "date": "2026-12-24"}).startswith("a 2026")
    assert schedule.say({"every": "hour", "at": "00:15"}) == "de hora a hora"


async def test_schedule_run_and_change(s, client, agent):  # noqa: F811
    auth = await signup(client)
    chat_id = await start(client, auth)
    user_id = uuid.UUID((await client.get("/auth/me", headers=auth)).json()["id"])
    ctx = ToolContext(s, user_id, uuid.UUID(chat_id))
    run = lambda tool, **a: TOOLS[tool].run(ctx, a)  # noqa: E731

    job = await run(
        "schedule_job", title="Notícias do setor", prompt="resume as notícias da banca",
        every="weekday", at="08:00",
    )  # fmt: skip
    assert job["when"] == "nos dias úteis às 08:00" and job["next_run"]
    assert "título" in (await run("schedule_job", title="", prompt="x", every="day"))["error"]
    assert (
        "tipo"
        in (await run("schedule_job", title="a", prompt="x", every="day", type="reviewer"))["error"]
    )
    past = await run("schedule_job", title="a", prompt="x", every="once", date="2020-01-01")
    assert "passou" in past["error"]
    as_agent = ToolContext(s, user_id, None, agent_id=uuid.uuid4())
    assert "não agenda" in (await TOOLS["schedule_job"].run(as_agent, {}))["error"]

    paused = await run("update_job", job="notícias", paused=True)
    assert paused["paused"] is True and paused["next_run"] is None
    moved = await run("update_job", job=job["job"], paused=False, every="day", at="07:30")
    assert moved["when"] == "todos os dias às 07:30"
    await run("update_job", job=job["job"], title="Banca", prompt="só Angola")

    # run now: the next tick makes it an agent, whose news comes to this chat
    await run("update_job", job="banca", run_now=True)
    agent["script"] = [{"text": ["Três notícias."]}]
    await queue.tick(s, wait=True)
    assert "«só Angola»" in agent["stream"][-1]["history"][0]["text"]
    listed = (await run("list_jobs"))["jobs"]
    assert listed[0]["last_run"]["status"] == "done" and listed[0]["next_run"]
    messages = (await client.get(f"/chats/{chat_id}/messages", headers=auth)).json()
    assert "Três notícias." in messages[-1]["content"]

    # a "once" runs once, then rests
    once = await run("schedule_job", title="Lembrete", prompt="x", every="once", at="09:00")
    await run("update_job", job=once["job"], run_now=True)
    agent["script"] = [{"text": ["ok"]}]
    await queue.tick(s, wait=True)
    assert (await run("list_jobs"))["jobs"][1]["paused"] is True

    assert "não encontrei" in (await run("update_job", job="nada"))["error"]
    await run("schedule_job", title="Banca 2", prompt="x", every="day")
    assert "mais do que uma" in (await run("update_job", job="banca"))["error"]
    assert (await run("update_job", job="lembrete", delete=True))["deleted"] == "Lembrete"
    assert TOOLS["update_job"].label({"delete": True}) == "Apaguei a tarefa agendada"


async def test_too_many_jobs(s, client, monkeypatch):  # noqa: F811
    auth = await signup(client)
    user_id = uuid.UUID((await client.get("/auth/me", headers=auth)).json()["id"])
    ctx = ToolContext(s, user_id, None)
    monkeypatch.setattr(schedule, "MAX_JOBS", 1)
    await TOOLS["schedule_job"].run(ctx, {"title": "a", "prompt": "x", "every": "day"})
    out = await TOOLS["schedule_job"].run(ctx, {"title": "b", "prompt": "x", "every": "day"})
    assert "já tens 1" in out["error"]


async def test_morning_brief(s, client, agent):  # noqa: F811
    auth = await signup(client)
    user_id = uuid.UUID((await client.get("/auth/me", headers=auth)).json()["id"])
    await client.patch("/me/settings", headers=auth, json={"brief": {"on_first_chat": True}})
    chat_id = await start(client, auth)
    async with get_sessionmaker()() as db:
        db.add(Notification(user_id=user_id, title="O agente «X» terminou."))
        db.add(
            ScheduledJob(
                user_id=user_id, title="Notícias", prompt="x", kind="scout",
                repeat={"every": "day", "at": "23:59"},
                next_run_at=dt.datetime.now(LUANDA).replace(hour=23, minute=59),
            )
        )  # fmt: skip
        await db.commit()
    await ask(client, auth, chat_id, "Bom dia")
    system = agent["stream"][-1]["system"]
    assert "primeira conversa do dia" in system and "«X» terminou" in system
    assert "hoje: Notícias" in system
    await ask(client, auth, chat_id, "E agora?")
    assert "primeira conversa do dia" not in agent["stream"][-1]["system"]


async def test_the_jobs_page(s, client, agent):  # noqa: F811
    auth = await signup(client)
    user_id = uuid.UUID((await client.get("/auth/me", headers=auth)).json()["id"])
    ctx = ToolContext(s, user_id, None)
    await TOOLS["schedule_job"].run(ctx, {"title": "Banca", "prompt": "x", "every": "weekday"})
    jobs = (await client.get("/scheduled-jobs", headers=auth)).json()
    assert jobs[0]["when"] == "nos dias úteis às 08:00" and jobs[0]["last_status"] is None
    jid = jobs[0]["id"]
    r = await client.patch(f"/scheduled-jobs/{jid}", headers=auth, json={"paused": True})
    assert r.json()["paused"] is True and r.json()["next_run_at"] is None
    assert (await client.post(f"/scheduled-jobs/{jid}/run", headers=auth)).json()["paused"] is False
    agent["script"] = [{"text": ["feito"]}]
    await queue.tick(s, wait=True)
    assert (await client.get("/scheduled-jobs", headers=auth)).json()[0]["last_status"] == "done"
    assert (await client.delete(f"/scheduled-jobs/{jid}", headers=auth)).status_code == 204
    assert (await client.delete(f"/scheduled-jobs/{jid}", headers=auth)).status_code == 404
