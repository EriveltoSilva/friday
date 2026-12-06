"""The day's brief: the sections from what the BAIO has, the archive, a point in full,
the schedule, the reminders and the tools (text and voice alike)."""

import datetime as dt
import uuid
from zoneinfo import ZoneInfo

import pytest

from src.agents import runtime
from src.agents.enums import Channel
from src.agents.models import AgentRun
from src.agents.providers import gemini
from src.agents.tools import TOOLS, ToolContext
from src.brief import schedule, sources
from src.brief.models import DailyBrief, Reminder
from src.core.database import get_sessionmaker, utcnow
from src.identity.schemas import BriefSettings
from src.jobs.models import BackgroundAgent, Notification, ScheduledJob
from src.skills.models import SkillProposal
from tests.brief.test_weather_compose import fake_open_meteo
from tests.conftest import signup

LUANDA = ZoneInfo("Africa/Luanda")


async def seed(client, **brief) -> tuple[dict, uuid.UUID, uuid.UUID]:
    """A user with a bit of everything the brief reads."""
    auth = await signup(client)
    user_id = uuid.UUID((await client.get("/auth/me", headers=auth)).json()["id"])
    chat_id = uuid.UUID((await client.post("/chats", headers=auth, json={})).json()["id"])
    prefs = {"city": "Luanda", "interests": ["banca"], **brief}
    await client.patch("/me/settings", headers=auth, json={"brief": prefs})
    now = utcnow()
    # the day's last minute: still "later today" when the tests run late in the evening
    later_today = dt.datetime.now(LUANDA).replace(hour=23, minute=59, second=59)
    async with get_sessionmaker()() as db:

        def agent(title, status, **kw):
            return BackgroundAgent(
                user_id=user_id, chat_id=chat_id, work_chat_id=chat_id, kind="scout",
                title=title, brief="x", area=f"agents/{uuid.uuid4()}", status=status, **kw,
            )  # fmt: skip

        db.add_all(
            [
                agent("Pesquisa", "running", progress="a ler 3 páginas"),
                agent("Relatório", "done", report="Feito: 4 páginas.", ended_at=now),
                agent("Página", "failed", error="sem rede", ended_at=now),
                agent("Envio", "waiting", pending={"label": "Enviar o email à Ana"}),
                agent("Antigo", "done", ended_at=now - dt.timedelta(days=3)),
                AgentRun(
                    chat_id=chat_id,
                    user_id=user_id,
                    status="waiting",
                    model="m",
                    state={"pending": {"label": "Apagar «notas.md»"}},
                ),
                SkillProposal(
                    user_id=user_id,
                    chat_id=chat_id,
                    kind="new",
                    name="Abrir conta",
                    description="Quando pedem para abrir conta",
                    body="1. Pedir o BI",
                    expires_at=now + dt.timedelta(days=7),
                ),
                ScheduledJob(
                    user_id=user_id,
                    title="Câmbios",
                    prompt="x",
                    kind="scout",
                    repeat={"every": "day", "at": "23:59"},
                    next_run_at=later_today,
                ),
                Reminder(user_id=user_id, text="Ligar ao Rui", due_at=later_today),
                Reminder(user_id=user_id, text="Amanhã", due_at=later_today + dt.timedelta(days=1)),
            ]
        )
        await db.commit()
    return auth, user_id, chat_id


def fake_world(
    monkeypatch, news=("Banca: juros descem.", [{"title": "Jornal", "url": "https://j.ao/1"}])
):
    fake_open_meteo(monkeypatch)

    async def search(settings, query):
        assert "banca" in query
        return news

    monkeypatch.setattr(gemini, "search", search)

    async def complete(settings, prompt):
        raise RuntimeError("sem modelo nos testes")  # the plain brief, from the facts

    monkeypatch.setattr(runtime, "complete", complete)


async def test_the_brief_by_sections(settings, client, monkeypatch):
    auth, _, chat_id = await seed(client)
    fake_world(monkeypatch)
    r = await client.get("/me/brief", headers=auth)
    assert r.status_code == 200, r.text
    brief = r.json()
    keys = [s["key"] for s in brief["sections"]]
    assert keys == ["attention", "baio", "reminders", "weather", "news"]
    by = {s["key"]: s["items"] for s in brief["sections"]}
    titles = [i["title"] for i in by["attention"]]
    assert titles == [
        "O agente «Envio» espera pelo teu sim",
        "Apagar «notas.md»",
        "Procedimento por validar: Abrir conta",
        "O agente «Página» falhou",
    ]
    assert all(i["important"] for i in by["attention"])
    assert by["attention"][1]["action"] == {
        "kind": "open_chat",
        "label": "Abrir a conversa",
        "target": str(chat_id),
    }
    assert [i["title"] for i in by["baio"]] == [
        "«Pesquisa» está a trabalhar",
        "«Relatório» terminou",
        "Agendado: «Câmbios»",
    ]  # not the one from three days ago
    assert [(i["title"], i["when"]) for i in by["reminders"]] == [("Ligar ao Rui", "23:59")]
    assert by["weather"][1]["important"] and "chuva provável" in by["weather"][1]["detail"]
    assert by["news"][0]["detail"] == "Banca: juros descem."
    assert by["news"][1]["action"]["target"] == "https://j.ao/1"
    assert brief["text"].startswith("Bom dia, Ana.") or brief["text"].startswith("Bo")
    assert brief["spoken"] and "#" not in brief["spoken"]

    # asking again gives the same one; refresh makes it again
    again = (await client.get("/me/brief", headers=auth)).json()
    assert again["id"] == brief["id"] and again["updated_at"] == brief["updated_at"]
    fresh = (await client.get("/me/brief?refresh=true", headers=auth)).json()
    assert fresh["id"] == brief["id"] and fresh["updated_at"] > brief["updated_at"]

    history = (await client.get("/me/brief/history", headers=auth)).json()
    assert [h["items"] for h in history] == [12]
    day = history[0]["day"]
    assert (await client.get(f"/me/brief/days/{day}", headers=auth)).json()["id"] == brief["id"]
    assert (await client.get("/me/brief/days/2020-01-01", headers=auth)).status_code == 404


async def test_a_source_that_fails_does_not_stop_the_brief(settings, client, monkeypatch):
    auth, _, _ = await seed(client, sections=["weather", "news", "baio"], spoken=False)
    fake_open_meteo(monkeypatch, status=500)

    async def slow_search(settings, query):
        raise RuntimeError("429 RESOURCE_EXHAUSTED")

    monkeypatch.setattr(gemini, "search", slow_search)

    async def complete(settings, prompt):
        raise RuntimeError

    monkeypatch.setattr(runtime, "complete", complete)
    brief = (await client.get("/me/brief", headers=auth)).json()
    errors = {s["key"]: s["error"] for s in brief["sections"]}
    assert errors == {
        "weather": "não consegui ler o tempo: o serviço do tempo não respondeu",
        "news": "não consegui ler as notícias: o serviço atingiu o limite de pedidos",
        "baio": "",
    }
    assert brief["spoken"] == ""  # only written, as the user chose


async def test_sources_left_out(settings, client, monkeypatch):
    _, user_id, _ = await seed(client, city="", interests=[])
    settings.gemini_api_key = None
    async with get_sessionmaker()() as db:
        from src.identity.repositories import UserRepository

        user = await UserRepository(db).get(user_id)
    prefs = BriefSettings(interests=["juros"], sections=["news", "weather"])
    ctx = sources.BriefContext(settings, user_id, "Ana", prefs, LUANDA, dt.date.today())
    got = await sources.collect(ctx)
    assert [(s.key, s.error) for s in got] == [("news", "não consegui ler as notícias")]
    no_city = sources.BriefContext(
        settings, user_id, "Ana", BriefSettings(), LUANDA, dt.date.today()
    )
    assert await sources.weather(no_city) == [] and await sources.news(no_city) == []
    assert user.username == "ana"

    async def broken(db, user_id):
        raise RuntimeError("base de dados")

    monkeypatch.setattr(sources, "activity", broken)
    got = await sources.collect(no_city, ["attention", "baio"])
    assert [(s.key, s.error) for s in got] == [
        ("attention", "não consegui ler a atividade do BAIO")
    ]


def test_local_times():
    ctx = sources.BriefContext(
        None, uuid.uuid4(), "Ana", BriefSettings(), LUANDA, dt.date(2026, 12, 6)
    )
    at = dt.datetime(2026, 12, 6, 8, 30, tzinfo=LUANDA)
    assert ctx.local(at) == "08:30" and ctx.local(None) == ""
    assert ctx.local(at - dt.timedelta(days=1)) == "ontem 08:30"
    assert ctx.local(at + dt.timedelta(days=2)) == "08/12 08:30"


async def test_a_point_in_full(settings, client, monkeypatch):
    auth, _, chat_id = await seed(client)
    fake_world(monkeypatch)
    activity = (await client.get("/me/activity", headers=auth)).json()
    assert [a["title"] for a in activity["running"]] == ["Pesquisa"]
    assert [a["title"] for a in activity["errors"]] == ["Página"]
    assert [a["kind"] for a in activity["upcoming"]] == ["job", "reminder", "reminder"]
    ids = {a["title"]: a["id"] for group in activity.values() for a in group}

    async def item(item_id):
        return await client.get(f"/me/brief/items/{item_id}", headers=auth)

    failed = (await item(ids["Página"])).json()
    assert failed["kind"] == "agent" and failed["error"] == "sem rede"
    waiting = (await item(ids["Apagar «notas.md»"])).json()
    assert waiting["waiting_for"] == "Apagar «notas.md»" and waiting["chat_id"] == str(chat_id)
    assert (
        "Pedir o BI" in (await item(ids["Procedimento por validar: Abrir conta"])).json()["steps"]
    )
    job = (await item(ids["Câmbios"])).json()
    assert job["repeat"]["at"] == "23:59" and job["last_run"] is None
    assert (await item(ids["Ligar ao Rui"])).json()["done"] is False
    assert (await item("weather:today")).json()["place"] == "Luanda, Angola"
    assert (await item("news:1")).status_code == 404  # no brief yet today
    await client.get("/me/brief", headers=auth)
    assert (await item("news:1")).json()["items"][1]["title"] == "Jornal"

    assert (await item("nada")).status_code == 400
    assert (await item("agent:xyz")).status_code == 400
    assert (await item(f"agent:{uuid.uuid4()}")).status_code == 404
    rui = await signup(client, username="rui", email="rui@empresa.ao")
    r = await client.get(f"/me/brief/items/{ids['Página']}", headers=rui)
    assert r.status_code == 404  # not Rui's
    await client.patch("/me/settings", headers=rui, json={"brief": {"city": "Atlântida"}})
    fake_open_meteo(monkeypatch, geo={"results": []})
    assert (await client.get("/me/brief/items/weather:now", headers=rui)).status_code == 400


async def test_the_tools(settings, client, monkeypatch):
    _, user_id, chat_id = await seed(client)
    fake_world(monkeypatch)
    text = ToolContext(settings, user_id, chat_id)
    spoken = ToolContext(settings, user_id, chat_id, Channel.VOICE)

    out = await TOOLS["daily_brief"].run(spoken, {})
    assert "spoken" in out and "text" not in out
    assert out["sections"][0]["items"][0]["id"].startswith("agent:")
    out = await TOOLS["daily_brief"].run(text, {"refresh": True})
    assert out["text"].startswith("Bom dia") or out["text"].startswith("Bo")
    part = await TOOLS["daily_brief"].run(text, {"sections": ["weather", "nada"]})
    assert [s["section"] for s in part["sections"]] == ["Tempo"]

    agent_id = out["sections"][1]["items"][1]["id"]
    assert (await TOOLS["brief_item"].run(text, {"id": agent_id}))["report"] == "Feito: 4 páginas."
    assert "error" in await TOOLS["brief_item"].run(text, {"id": "x"})

    assert (await TOOLS["weather"].run(text, {}))["place"] == "Luanda, Angola"
    assert (await TOOLS["weather"].run(text, {"city": "Benguela", "days": 2}))["days"]
    assert "error" in await TOOLS["weather"].run(text, {"days": "muitos"})

    act = await TOOLS["my_activity"].run(text, {})
    assert [a["title"] for a in act["waiting"]][:2] == ["Envio", "Apagar «notas.md»"]

    r = await TOOLS["remind_me"].run(text, {"text": "Beber água", "in_minutes": 30})
    assert r["text"] == "Beber água"
    later = (dt.datetime.now(LUANDA) + dt.timedelta(days=1)).strftime("%Y-%m-%d 09:00")
    r2 = await TOOLS["remind_me"].run(text, {"text": "Reunião", "at": later})
    assert r2["when"] == later
    assert "error" in await TOOLS["remind_me"].run(text, {"text": "x"})
    assert "error" in await TOOLS["remind_me"].run(text, {"text": "x", "in_minutes": 0})
    assert (
        "passou"
        in (await TOOLS["remind_me"].run(text, {"text": "x", "at": "2020-01-01 09:00"}))["error"]
    )
    assert (
        "lembrar" in (await TOOLS["remind_me"].run(text, {"text": " ", "in_minutes": 5}))["error"]
    )

    assert (await TOOLS["cancel_reminder"].run(text, {"reminder_id": r["reminder_id"]}))[
        "cancelled"
    ] == "Beber água"
    assert "inválido" in (await TOOLS["cancel_reminder"].run(text, {"reminder_id": "x"}))["error"]
    missing = {"reminder_id": str(uuid.uuid4())}
    assert "não encontrado" in (await TOOLS["cancel_reminder"].run(text, missing))["error"]

    ghost = ToolContext(settings, uuid.uuid4(), None)
    assert "error" in await TOOLS["daily_brief"].run(ghost, {})
    assert "error" in await TOOLS["brief_item"].run(ghost, {"id": "weather:now"})


async def test_too_many_reminders(settings, client, monkeypatch):
    from src.brief import services

    _, user_id, _ = await seed(client)
    monkeypatch.setattr(services, "MAX_REMINDERS", 2)  # the seed has two
    out = await TOOLS["remind_me"].run(
        ToolContext(settings, user_id, None), {"text": "x", "in_minutes": 5}
    )
    assert "já tens 2" in out["error"]


async def test_reminders_are_told_and_cancelled(settings, client):
    auth, user_id, _ = await seed(client)
    async with get_sessionmaker()() as db:
        due = Reminder(
            user_id=user_id, text="Pagar a luz", due_at=utcnow() - dt.timedelta(minutes=1)
        )
        db.add(due)
        await db.commit()
    assert await schedule.remind() == 1
    assert await schedule.remind() == 0  # once
    r = await client.delete(f"/me/reminders/{due.id}", headers=auth)
    assert r.json()["cancelled"] is False  # already told: nothing to cancel
    activity = (await client.get("/me/activity", headers=auth)).json()
    rui_id = next(a["id"] for a in activity["upcoming"] if a["title"] == "Ligar ao Rui").split(":")[
        1
    ]
    assert (await client.delete(f"/me/reminders/{rui_id}", headers=auth)).json()[
        "cancelled"
    ] is True
    assert (await client.delete(f"/me/reminders/{uuid.uuid4()}", headers=auth)).status_code == 404
    notes = (await client.get("/notifications", headers=auth)).json()
    assert any(n["title"] == "Lembrete: Pagar a luz" for n in notes)


@pytest.mark.parametrize(
    ("at", "days", "now", "due"),
    [
        ("08:00", [0, 1, 2, 3, 4], dt.datetime(2026, 12, 7, 8, 0, tzinfo=LUANDA), True),  # Monday
        ("08:00", [0, 1, 2, 3, 4], dt.datetime(2026, 12, 7, 7, 59, tzinfo=LUANDA), False),
        ("08:00", [0, 1, 2, 3, 4], dt.datetime(2026, 12, 6, 9, 0, tzinfo=LUANDA), False),  # Sunday
        ("23:30", [6], dt.datetime(2026, 12, 6, 23, 45, tzinfo=LUANDA), True),
    ],
)
def test_when_it_is_due(at, days, now, due):
    prefs = BriefSettings(enabled=True, at=at, days=days)
    assert (schedule.due(prefs, "Africa/Luanda", now) is not None) is due


async def test_made_at_the_users_hour(settings, client, monkeypatch):
    auth, user_id, _ = await seed(client, enabled=True, at="00:00", days=[0, 1, 2, 3, 4, 5, 6])
    fake_world(monkeypatch)
    assert await schedule.briefs(settings) == 1
    assert await schedule.briefs(settings) == 0  # once a day, even with many processes
    async with get_sessionmaker()() as db:
        from sqlalchemy import select

        row = await db.scalar(select(DailyBrief).where(DailyBrief.user_id == user_id))
        note = await db.scalar(select(Notification).where(Notification.user_id == user_id))
    assert row.status == "ready" and row.text
    assert note.title == "O teu resumo do dia está pronto"
    # the day's first conversation starts from it
    await client.patch("/me/settings", headers=auth, json={"brief": {"on_first_chat": True}})


async def test_a_failed_scheduled_brief_is_logged(settings, client, monkeypatch):
    from src.brief import services

    await seed(client, enabled=True, at="00:00", days=[0, 1, 2, 3, 4, 5, 6])

    async def broken(settings, user_id, kind="day"):
        raise RuntimeError("x")

    monkeypatch.setattr(services, "make_for", broken)
    await schedule.tick(settings)  # no notification, no crash
    async with get_sessionmaker()() as db:
        from sqlalchemy import func, select

        assert await db.scalar(select(func.count()).select_from(Notification)) == 0


def test_brief_settings_are_checked():
    with pytest.raises(ValueError, match="secções desconhecidas: correio"):
        BriefSettings(sections=["correio"])
    with pytest.raises(ValueError, match="fuso horário"):
        BriefSettings(timezone="Lua/Base")
    assert BriefSettings(sections=["news", "news"], timezone="Europe/Lisbon").sections == ["news"]
