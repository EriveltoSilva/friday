"""Google: Gmail by history (the first read: the last month; then only what changed; an
expired history reads again), Calendar, Tasks, Drive (the recent files, a few pages),
Contacts, and the actions (a reply draft in the thread, answering, completing)."""

import base64
import datetime as dt
import uuid
from zoneinfo import ZoneInfo

from sqlalchemy import func, select

from src.agents.enums import Channel
from src.agents.tools import TOOLS, ToolContext
from src.connectors import google, sync
from src.connectors.http import Api
from src.connectors.models import ConnectorItem, ConnectorSync
from src.core.database import get_sessionmaker
from tests.conftest import signup
from tests.connectors.fakes import account, b64, install, iso

GM = "/gmail/v1/users/me"


def message(mid, subject, labels=("INBOX", "UNREAD")):
    return {
        "id": mid,
        "threadId": "T1",
        "labelIds": list(labels),
        "internalDate": "1796000000000",
        "snippet": "resumo",
        "payload": {
            "mimeType": "multipart/alternative",
            "headers": [
                {"name": "Subject", "value": subject},
                {"name": "From", "value": "Ana <ana@b.ao>"},
                {"name": "To", "value": "eu@b.ao, rui@b.ao"},
                {"name": "Message-ID", "value": "<m@b>"},
            ],
            "parts": [
                {"mimeType": "text/html", "body": {"data": b64("<p>Olá <b>mundo</b></p>")}},
                {"mimeType": "text/plain", "body": {"data": b64("O crédito foi aprovado.")}},
            ],
        },
    }


def gmail(fake):
    fake.on("GET", f"{GM}/profile", {"historyId": "100"})
    fake.on(
        "GET",
        f"{GM}/messages",
        lambda r: (
            {"messages": [{"id": "g1"}], "nextPageToken": "P2"}
            if "pageToken" not in str(r.url)
            else {"messages": [{"id": "g2"}]}
        ),
    )
    fake.on(
        "GET",
        f"{GM}/messages/g1",
        message("g1", "Crédito aprovado", ("INBOX", "UNREAD", "IMPORTANT")),
    )
    fake.on("GET", f"{GM}/messages/g2", message("g2", "Newsletter", ("INBOX",)))
    fake.on("GET", f"{GM}/messages/g3", message("g3", "Nova reunião"))
    fake.on(
        "GET",
        f"{GM}/history",
        {
            "history": [
                {"messagesAdded": [{"message": {"id": "g3"}}]},
                {"messagesAdded": [{"message": {"id": "g9"}}]},
            ],
            "historyId": "120",
        },
    )


async def test_gmail_by_history(settings, client, monkeypatch):
    fake = install(monkeypatch)
    gmail(fake)
    auth = await signup(client)
    user_id = uuid.UUID((await client.get("/auth/me", headers=auth)).json()["id"])
    acc = await account(settings, user_id, "google")
    async with get_sessionmaker()() as db:
        mail = await db.scalar(
            select(ConnectorSync).where(
                ConnectorSync.account_id == acc, ConnectorSync.source == "mail"
            )
        )
    await sync.run(settings, mail.id)  # two pages, then the history id
    async with get_sessionmaker()() as db:
        s = await db.get(ConnectorSync, mail.id)
        assert s.cursor == "h:100" and s.items == 2
        g1 = await db.scalar(select(ConnectorItem).where(ConnectorItem.ref == "g1"))
    assert g1.body == "O crédito foi aprovado." and g1.important and not g1.done
    assert g1.people == ["eu@b.ao", "rui@b.ao"] and g1.who == "Ana"
    await sync.run(settings, mail.id)  # only what was added (g9 is gone already)
    async with get_sessionmaker()() as db:
        s = await db.get(ConnectorSync, mail.id)
        assert s.cursor == "h:120"
        assert await db.scalar(select(func.count()).select_from(ConnectorItem)) == 3

    fake.on("GET", f"{GM}/history", (404, {"error": "too old"}))  # read again from the start
    await sync.run(settings, mail.id)
    async with get_sessionmaker()() as db:
        assert (await db.get(ConnectorSync, mail.id)).cursor == "h:100"

    # a reply draft, in the same thread, with the headers of a reply
    ctx = ToolContext(settings, user_id, None, Channel.TEXT)
    found = await TOOLS["search_my_data"].run(ctx, {"query": "crédito aprovado"})
    fake.on("GET", f"{GM}/messages/g1", message("g1", "Crédito aprovado"))
    fake.on("POST", f"{GM}/drafts", {"id": "DR1"})
    out = await TOOLS["draft_reply"].run(ctx, {"id": found["found"][0]["id"], "text": "Obrigado!"})
    assert out == {"draft": "DR1", "where": "Rascunhos do Gmail", "item": "Crédito aprovado"}
    raw = base64.urlsafe_b64decode(fake.calls[-1][2]["message"]["raw"]).decode()
    assert "In-Reply-To: <m@b>" in raw and "Subject: Re: =?utf-8?q?Cr=C3=A9dito?= aprovado" in raw
    assert fake.calls[-1][2]["message"]["threadId"] == "T1"


async def test_calendar_tasks_files_contacts_and_actions(settings, client, monkeypatch):
    fake = install(monkeypatch)
    fake.on(
        "GET",
        "/calendar/v3/calendars/primary/events",
        {
            "items": [
                {
                    "id": "ev1",
                    "summary": "Revisão",
                    "start": {"dateTime": iso(30) + "Z"},
                    "end": {"dateTime": iso(90) + "Z"},
                    "attendees": [
                        {"email": "eu@b.ao", "self": True, "responseStatus": "needsAction"},
                        {"email": "ana@b.ao", "displayName": "Ana"},
                    ],
                    "organizer": {"email": "ana@b.ao"},
                    "htmlLink": "https://cal/ev1",
                },
                {
                    "id": "ev2",
                    "summary": "Cancelada",
                    "status": "cancelled",
                    "start": {"date": "2026-12-08"},
                },
            ]
        },
    )
    fake.on("GET", "/tasks/v1/users/@me/lists", {"items": [{"id": "TL", "title": "Pessoal"}]})
    fake.on(
        "GET",
        "/tasks/v1/lists/TL/tasks",
        {"items": [{"id": "k1", "title": "Pagar renda", "status": "needsAction"}]},
    )
    fake.on(
        "GET",
        "/drive/v3/files",
        lambda r: (
            {
                "files": [{"id": "d1", "name": "Plano.pdf", "modifiedTime": iso(-5) + "Z"}],
                "nextPageToken": "N",
            }
        ),
    )
    fake.on(
        "GET",
        "/v1/people/me/connections",
        {
            "connections": [
                {
                    "resourceName": "people/1",
                    "names": [{"displayName": "Rui"}],
                    "emailAddresses": [{"value": "rui@b.ao"}],
                    "organizations": [{"name": "BAI", "title": "Gestor"}],
                },
            ]
        },
    )
    auth = await signup(client)
    user_id = uuid.UUID((await client.get("/auth/me", headers=auth)).json()["id"])
    acc = await account(settings, user_id, "google")
    async with get_sessionmaker()() as db:
        syncs = {
            s.source: s.id
            for s in (
                await db.scalars(select(ConnectorSync).where(ConnectorSync.account_id == acc))
            ).all()
        }
    for source in ("calendar", "tasks", "files", "contacts"):
        await sync.run(settings, syncs[source])
    async with get_sessionmaker()() as db:
        kinds = dict(
            (
                await db.execute(
                    select(ConnectorItem.kind, func.count()).group_by(ConnectorItem.kind)
                )
            ).all()
        )
    assert kinds == {"event": 1, "task": 1, "file": 1, "contact": 1}  # the cancelled one isn't kept
    drive_pages = [c for c in fake.calls if c[1] == "/drive/v3/files"]
    assert len(drive_pages) == google.MAX_FILES // 100  # the recent ones, not the whole drive

    ctx = ToolContext(settings, user_id, None, Channel.TEXT)
    # the event's own day (in 30 minutes: after 23:30 that is already tomorrow)
    day = dt.datetime.fromisoformat(iso(30) + "+00:00").astimezone(ZoneInfo(settings.timezone))
    event = (await TOOLS["my_agenda"].run(ctx, {"day": day.date().isoformat()}))["meetings"][0]
    assert event["response"] == "needsAction" and event["people"] == ["eu@b.ao", "Ana"]
    fake.on(
        "GET",
        "/calendar/v3/calendars/primary/events/ev1",
        {"attendees": [{"email": "eu@b.ao", "self": True}, {"email": "ana@b.ao"}]},
    )
    fake.on("PATCH", "/calendar/v3/calendars/primary/events/ev1", {})
    out = await TOOLS["accept_meeting"].run(
        ctx, {"id": event["id"], "response": "tentative", "comment": "Talvez"}
    )
    assert out["answered"] == "tentative"
    me = fake.calls[-1][2]["attendees"][0]
    assert me["responseStatus"] == "tentative" and me["comment"] == "Talvez"
    task = (await TOOLS["my_tasks"].run(ctx, {}))["tasks"][0]
    fake.on("PATCH", "/tasks/v1/lists/TL/tasks/k1", {})
    assert (await TOOLS["complete_task"].run(ctx, {"id": task["id"]}))["completed"] is True
    contact = await TOOLS["search_my_data"].run(ctx, {"query": "Rui gestor", "source": "contacts"})
    assert contact["found"][0]["title"] == "Rui"


async def test_errors_said_plainly(monkeypatch):
    fake = install(monkeypatch)
    fake.on("GET", "/x/forbidden", (403, {}))
    fake.on("GET", "/x/slow", (429, {}))
    fake.on("GET", "/x/gone", (401, {}))
    api = Api("t", "https://example.org")
    import pytest

    from src.connectors.http import ConnectorError, Reconnect, when

    with pytest.raises(ConnectorError, match="permissão"):
        await api.get("/x/forbidden")
    with pytest.raises(ConnectorError, match="esperar"):
        await api.get("/x/slow")
    with pytest.raises(Reconnect):
        await api.get("/x/gone")
    with pytest.raises(ValueError):
        await google.fetch(api, "nada", None)
    assert when("") is None and when("não é data") is None
    assert when("2026-12-07T10:00:00").tzinfo is not None


async def test_ready_made_procedures_and_switching_off(settings, client):
    from src.skills.catalog import ensure_catalog
    from src.skills.repositories import SkillRepository

    assert await ensure_catalog(settings) == 2
    assert await ensure_catalog(settings) == 0  # once
    auth = await signup(client)
    user_id = uuid.UUID((await client.get("/auth/me", headers=auth)).json()["id"])
    async with get_sessionmaker()() as db:
        slugs = [s for s, _ in await SkillRepository(db).index(settings, user_id)]
    assert {"preparar-reuniao", "triagem-do-email"} <= set(slugs)
    r = await client.patch("/me/settings", headers=auth, json={"skills_off": ["triagem-do-email"]})
    assert r.json()["skills_off"] == ["triagem-do-email"]
    async with get_sessionmaker()() as db:
        slugs = [s for s, _ in await SkillRepository(db).index(settings, user_id)]
    assert "triagem-do-email" not in slugs and "preparar-reuniao" in slugs
