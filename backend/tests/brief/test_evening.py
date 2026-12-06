"""The end of the day (done today, for tomorrow, the first thing tomorrow) and the quiet
hours ("não incomodar") the notifications follow."""

import datetime as dt

from sqlalchemy import select

from src.agents.enums import Channel
from src.agents.tools import TOOLS, ToolContext
from src.brief import connected, schedule
from src.brief.models import DailyBrief, Reminder
from src.brief.schemas import BriefItem
from src.core.database import get_sessionmaker, utcnow
from src.identity.schemas import BriefSettings
from src.jobs.models import Notification
from tests.brief.test_brief import LUANDA, fake_world, seed
from tests.conftest import signup


async def test_the_end_of_the_day(settings, client, monkeypatch):
    auth, user_id, _ = await seed(client, timezone="Africa/Luanda")
    fake_world(monkeypatch)
    async with get_sessionmaker()() as db:
        db.add(Reminder(user_id=user_id, text="Pagar a luz", due_at=utcnow(), done_at=utcnow()))
        await db.commit()

    r = await client.get("/me/brief/evening", headers=auth)
    assert r.status_code == 200, r.text
    brief = r.json()
    assert brief["kind"] == "evening"
    keys = [s["key"] for s in brief["sections"]]
    assert keys == ["done", "tomorrow", "first"]
    done = [i["title"] for i in brief["sections"][0]["items"]]
    assert "«Relatório» terminou" in done and "Lembrete: Pagar a luz" in done
    later = [i["title"] for i in brief["sections"][1]["items"]]
    assert "O agente «Envio» espera pelo teu sim" in later
    first = brief["sections"][2]["items"][0]
    assert first["title"] == "Amanhã" and first["when"].startswith("amanhã")
    assert "Boa" in brief["text"] or "Bom" in brief["text"]

    # kept apart from the morning's: both exist the same day, the history lists the mornings
    morning = (await client.get("/me/brief", headers=auth)).json()
    assert morning["kind"] == "day" and morning["id"] != brief["id"]
    again = (await client.get("/me/brief/evening", headers=auth)).json()
    assert again["id"] == brief["id"]
    assert len((await client.get("/me/brief/history", headers=auth)).json()) == 1

    # by voice or text: daily_brief(evening=true), and the app shows its card
    ctx = ToolContext(settings, user_id, None, Channel.VOICE)
    out = await TOOLS["daily_brief"].run(ctx, {"evening": True})
    assert out["kind"] == "evening" and out["show_brief"] == "evening"
    assert TOOLS["daily_brief"].label({"evening": True}) == "Preparei o fecho do dia"


async def test_tomorrows_meeting_is_the_first_thing(settings, client, monkeypatch):
    auth, _, _ = await seed(client)
    fake_world(monkeypatch)

    async def tomorrow(ctx):
        return [BriefItem(id="event:1", title="Reunião com a Ana", when="amanhã 08:30")]

    monkeypatch.setattr(connected, "tomorrow", tomorrow)
    brief = (await client.get("/me/brief/evening", headers=auth)).json()
    first = brief["sections"][-1]
    assert first["key"] == "first" and first["items"][0]["title"] == "Reunião com a Ana"


async def test_a_quiet_end_of_the_day(settings, client, monkeypatch):
    auth = await signup(client)
    fake_world(monkeypatch)
    brief = (await client.get("/me/brief/evening", headers=auth)).json()
    assert brief["sections"] == [] and "Nada fica para amanhã" in brief["text"]


async def test_made_at_the_evening_hour(settings, client, monkeypatch):
    _, user_id, _ = await seed(client, evening=True, evening_at="00:00", days=list(range(7)))
    fake_world(monkeypatch)
    assert await schedule.briefs(settings) == 1  # only the evening: the morning is off
    assert await schedule.briefs(settings) == 0
    async with get_sessionmaker()() as db:
        row = await db.scalar(select(DailyBrief).where(DailyBrief.user_id == user_id))
        note = await db.scalar(select(Notification).where(Notification.user_id == user_id))
    assert row.kind == "evening"
    assert note.title == "O fecho do teu dia está pronto" and note.kind == "brief"


def test_quiet_hours():
    at = lambda h, m=0: dt.datetime(2026, 12, 7, h, m, tzinfo=LUANDA)  # noqa: E731
    night = BriefSettings()  # 20:00 to 08:00
    assert night.quiet(at(22)) and night.quiet(at(7, 59)) and not night.quiet(at(8))
    lunch = BriefSettings(quiet_from="13:00", quiet_to="14:00")
    assert lunch.quiet(at(13, 30)) and not lunch.quiet(at(14))
    assert not BriefSettings(quiet_from="10:00", quiet_to="10:00").quiet(at(10))
    assert BriefSettings(alerts=False).quiet(at(12))  # alerts off: everything is quiet


async def test_notifications_say_when_they_are_silent(settings, client):
    auth, user_id, _ = await seed(client, quiet_from="00:00", quiet_to="23:59")
    async with get_sessionmaker()() as db:
        db.add(Notification(user_id=user_id, title="Lembrete: x", kind="reminder", ref="1"))
        await db.commit()
    notes = (await client.get("/notifications", headers=auth)).json()
    assert notes[0]["silent"] is True and notes[0]["kind"] == "reminder"
    await client.patch(
        "/me/settings", headers=auth, json={"brief": {"quiet_from": "00:00", "quiet_to": "00:00"}}
    )
    assert (await client.get("/notifications", headers=auth)).json()[0]["silent"] is False
