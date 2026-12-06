"""Microsoft 365: connecting by OAuth (PKCE, signed state), reading by pages with a
checkpoint (an interrupted read resumes), only what changed, the index and its search,
the agent's tools (seen only when connected and on), the actions (always the user's yes),
the brief and the alerts, and "apagar tudo"."""

import datetime as dt
import uuid
from urllib.parse import parse_qs, urlsplit

from sqlalchemy import func, select

from src.agents.enums import Channel
from src.agents.policy import decide
from src.agents.tools import TOOLS, ToolContext, available
from src.connectors import index, sync
from src.connectors.models import ConnectorAccount, ConnectorChunk, ConnectorItem, ConnectorSync
from src.core.database import get_sessionmaker, utcnow
from src.jobs.models import Job, Notification
from tests.conftest import signup, skip_near_midnight
from tests.connectors.fakes import account, clients, install, iso

G = "/v1.0/me"
NEXT = "https://graph.microsoft.com/v1.0/me/mail-next"
DELTA = "https://graph.microsoft.com/v1.0/me/mail-delta"


def mail(mid, subject, **kw):
    return {
        "id": mid,
        "subject": subject,
        "from": {"emailAddress": {"name": "Ana", "address": "ana@b.ao"}},
        "toRecipients": [{"emailAddress": {"name": "Eu", "address": "eu@b.ao"}}],
        "receivedDateTime": iso(-5),
        "body": {"content": kw.pop("body", "Olá.")},
        "importance": kw.pop("importance", "normal"),
        "isRead": kw.pop("isRead", False),
        "webLink": f"https://outlook/{mid}",
        "conversationId": "c1",
        **kw,
    }


def graph(fake):
    fake.on(
        "GET",
        f"{G}/mailFolders/inbox/messages/delta",
        {
            "value": [
                mail(
                    "m1",
                    "Orçamento 2027",
                    body="O orçamento do crédito habitação sobe 3%.",
                    importance="high",
                )
            ],
            "@odata.nextLink": NEXT,
        },
    )
    fake.on(
        "GET",
        f"{G}/mail-next",
        {"value": [mail("m2", "Almoço", isRead=True)], "@odata.deltaLink": DELTA},
    )
    fake.on(
        "GET",
        f"{G}/mail-delta",
        {"value": [{"id": "m2", "@removed": {"reason": "deleted"}}], "@odata.deltaLink": DELTA},
    )
    fake.on(
        "GET",
        f"{G}/calendarView",
        {
            "value": [
                {
                    "id": "e1",
                    "subject": "Comité de crédito",
                    "start": {"dateTime": iso(8)},
                    "end": {"dateTime": iso(68)},
                    "organizer": {"emailAddress": {"name": "Rui"}},
                    "attendees": [{"emailAddress": {"name": "Ana"}}],
                    "location": {"displayName": "Sala 3"},
                    "responseStatus": {"response": "none"},
                    "webLink": "https://outlook/e1",
                },
                {
                    "id": "e2",
                    "subject": "Amanhã cedo",
                    "start": {"dateTime": iso(60 * 24)},
                    "end": {"dateTime": iso(60 * 25)},
                },
            ]
        },
    )
    fake.on("GET", f"{G}/todo/lists", {"value": [{"id": "L1", "displayName": "Trabalho"}]})
    fake.on(
        "GET",
        f"{G}/todo/lists/L1/tasks",
        {
            "value": [
                {
                    "id": "t1",
                    "title": "Enviar relatório",
                    "status": "notStarted",
                    "importance": "high",
                    "dueDateTime": {"dateTime": iso(-60 * 24)},
                },
            ]
        },
    )
    fake.on(
        "GET",
        f"{G}/drive/root/delta",
        {
            "value": [
                {
                    "id": "f1",
                    "name": "Proposta.docx",
                    "file": {"mimeType": "x"},
                    "webUrl": "https://od/f1",
                    "parentReference": {"path": "/drive/root:/Clientes"},
                    "lastModifiedDateTime": iso(-90),
                },
                {"id": "d1", "name": "Pasta", "folder": {}},
            ],
            "@odata.deltaLink": "https://graph.microsoft.com/v1.0/me/files-delta",
        },
    )
    fake.on(
        "GET",
        f"{G}/contacts/delta",
        {
            "value": [
                {
                    "id": "p1",
                    "displayName": "Ana Silva",
                    "emailAddresses": [{"address": "ana@b.ao"}],
                    "companyName": "BAI",
                    "businessPhones": ["+244 900"],
                },
            ],
            "@odata.deltaLink": "https://graph.microsoft.com/v1.0/me/contacts-delta",
        },
    )


async def _syncs(account_id) -> dict[str, uuid.UUID]:
    async with get_sessionmaker()() as db:
        rows = (
            await db.scalars(select(ConnectorSync).where(ConnectorSync.account_id == account_id))
        ).all()
        return {s.source: s.id for s in rows}


async def _count(model, *where) -> int:
    async with get_sessionmaker()() as db:
        return await db.scalar(select(func.count()).select_from(model).where(*where))


async def test_connect_by_oauth(settings, client, monkeypatch):
    fake = install(monkeypatch)
    auth = await signup(client)
    listed = (await client.get("/connectors", headers=auth)).json()
    ms = next(c for c in listed if c["name"] == "microsoft")
    assert ms["available"] is False and ms["account"] is None  # no app registered yet
    r = await client.post("/connectors/microsoft/connect", headers=auth, json={})
    assert r.status_code == 400 and "administrador" in r.json()["detail"]

    clients(settings)
    r = await client.post(
        "/connectors/microsoft/connect", headers=auth, json={"back": "/meu-agente"}
    )
    url = urlsplit(r.json()["url"])
    q = parse_qs(url.query)
    assert url.netloc == "login.microsoftonline.com" and "/organizations/" in url.path
    assert q["client_id"] == ["ms-app"] and q["code_challenge_method"] == ["S256"]
    assert "Mail.ReadWrite" in q["scope"][0] and "offline_access" in q["scope"][0]
    assert q["redirect_uri"] == ["http://localhost:3000/api/connectors/oauth/callback"]

    r = await client.get(
        "/connectors/oauth/callback", params={"state": q["state"][0], "code": "C1"}
    )
    assert r.status_code == 303 and r.headers["location"].endswith("/meu-agente?ligado=microsoft")
    sent = fake.token_calls[-1]
    assert sent["grant_type"] == "authorization_code" and sent["code_verifier"]
    listed = (await client.get("/connectors", headers=auth)).json()
    acc = next(c for c in listed if c["name"] == "microsoft")["account"]
    assert acc["label"] == "erivelto@empresa.ao" and acc["enabled"]
    assert {s["source"] for s in acc["syncs"]} == {"mail", "calendar", "tasks", "files", "contacts"}
    assert "AT-1" not in str(listed)  # the tokens are never shown
    assert await _count(Job, Job.kind == "connector") == 5  # the first read, queued

    # refused, cancelled, or a forged state: back to the page, saying so
    bad = await client.get("/connectors/oauth/callback", params={"state": "x", "code": "C"})
    assert "erro=" in bad.headers["location"]
    no = await client.get(
        "/connectors/oauth/callback", params={"state": q["state"][0], "error": "access_denied"}
    )
    assert no.headers["location"].endswith("?erro=access_denied")
    assert (await client.post("/connectors/nada/connect", headers=auth, json={})).status_code == 404


async def test_read_by_pages_resume_and_only_what_changed(settings, client, monkeypatch):
    fake = install(monkeypatch)
    graph(fake)
    auth = await signup(client)
    user_id = uuid.UUID((await client.get("/auth/me", headers=auth)).json()["id"])
    acc = await account(settings, user_id)
    syncs = await _syncs(acc)

    # the second page fails: the first is kept, and the cursor waits there
    fake.on("GET", f"{G}/mail-next", (503, {"error": "busy"}))
    await sync.run(settings, syncs["mail"])
    async with get_sessionmaker()() as db:
        s = await db.get(ConnectorSync, syncs["mail"])
        assert s.cursor == NEXT and s.paging and "503" in s.last_error and s.last_sync is None
    assert await _count(ConnectorItem, ConnectorItem.account_id == acc) == 1

    graph(fake)  # back up: it resumes at the second page, then keeps the delta link
    await sync.run(settings, syncs["mail"])
    async with get_sessionmaker()() as db:
        s = await db.get(ConnectorSync, syncs["mail"])
        assert s.cursor == DELTA and not s.paging and s.last_error is None and s.items == 2
    before = await _count(ConnectorChunk)

    await sync.run(settings, syncs["mail"])  # the delta: m2 deleted, m1 unchanged (not rechunked)
    assert await _count(ConnectorItem, ConnectorItem.ref == "m2") == 0
    assert await _count(ConnectorChunk) == before - 1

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
    assert kinds == {"email": 1, "event": 2, "task": 1, "file": 1, "contact": 1}  # no folders

    # the calendar is read whole: a meeting no longer there is gone
    fake.on("GET", f"{G}/calendarView", {"value": []})
    await sync.run(settings, syncs["calendar"])
    assert await _count(ConnectorItem, ConnectorItem.kind == "event") == 0


async def test_tokens_refresh_and_a_withdrawn_consent(settings, client, monkeypatch):
    fake = install(monkeypatch)
    graph(fake)
    clients(settings)
    auth = await signup(client)
    user_id = uuid.UUID((await client.get("/auth/me", headers=auth)).json()["id"])
    acc = await account(settings, user_id, expires_in=10)  # about to expire
    syncs = await _syncs(acc)
    await sync.run(settings, syncs["contacts"])
    assert fake.token_calls[-1]["grant_type"] == "refresh_token"

    fake.token_answer = {"error": "invalid_grant"}
    async with get_sessionmaker()() as db:  # expired again
        a = await db.get(ConnectorAccount, acc)
        from src.connectors import oauth

        tokens = oauth.secret_of(settings, a)
        tokens["expires_at"] = 0
        from src.core.security import seal

        a.secret = seal(settings, __import__("json").dumps(tokens))
        await db.commit()
    await sync.run(settings, syncs["contacts"])
    async with get_sessionmaker()() as db:
        a = await db.get(ConnectorAccount, acc)
        assert "liga a conta de novo" in a.last_error
    assert await sync.enqueue_due(settings) == 0  # it waits for the user to connect again


async def test_search_with_weighted_rrf(settings, client, monkeypatch):
    fake = install(monkeypatch)
    graph(fake)
    auth = await signup(client)
    user_id = uuid.UUID((await client.get("/auth/me", headers=auth)).json()["id"])
    acc = await account(settings, user_id)
    syncs = await _syncs(acc)
    for source in ("mail", "files", "contacts"):
        await sync.run(settings, syncs[source])
        await sync.run(settings, syncs[source])

    a, b, c = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    fused = index.fuse({"text": [a, b], "vector": [b, c]})
    assert next(x for x, _ in fused) == b  # in both lists: first
    assert round(fused[0][1], 6) == round(0.5 / 62 + 0.5 / 61, 6)

    async with get_sessionmaker()() as db:
        found = await index.search(db, settings, user_id, "orçamento crédito")
        assert found[0][0].title == "Orçamento 2027"
        assert await index.search(db, settings, user_id, "orçamento", kinds=["file"]) == []
        by_person = await index.search(db, settings, user_id, "orçamento", person="ana")
        assert by_person and by_person[0][0].who == "Ana"
        assert await index.search(db, settings, user_id, "  ") == []
        other = await index.search(db, settings, uuid.uuid4(), "orçamento")
        assert other == []  # never someone else's


async def test_tools_seen_only_when_connected_and_on(settings, client, monkeypatch):
    skip_near_midnight()
    fake = install(monkeypatch)
    graph(fake)
    auth = await signup(client)
    user_id = uuid.UUID((await client.get("/auth/me", headers=auth)).json()["id"])
    hidden = await available.hidden(user_id)
    assert {"search_my_data", "my_agenda", "my_inbox", "draft_reply"} <= hidden

    acc = await account(settings, user_id)
    for source, sid in (await _syncs(acc)).items():
        await sync.run(settings, sid)
        if source == "mail":
            await sync.run(settings, sid)
    assert not {"search_my_data", "my_agenda", "my_tasks"} & await available.hidden(user_id)
    ctx = ToolContext(settings, user_id, None, Channel.TEXT)
    run = lambda name, **a: TOOLS[name].run(ctx, a)  # noqa: E731

    agenda = await run("my_agenda", day="hoje")
    assert agenda["meetings"][0]["title"] == "Comité de crédito"
    assert agenda["meetings"][0]["location"] == "Sala 3" and "_nota" in agenda
    tomorrow = await run("my_agenda", day="amanhã")
    assert tomorrow["meetings"][0]["title"] == "Amanhã cedo"
    inbox = await run("my_inbox", filter="important")
    assert inbox["emails"][0]["title"] == "Orçamento 2027"
    tasks = await run("my_tasks")
    assert tasks["tasks"][0]["title"] == "Enviar relatório"
    found = await run("search_my_data", query="orçamento", source="mail", since="2020-01-01")
    mail_id = found["found"][0]["id"]
    assert "since é uma data" in (await run("search_my_data", query="x", since="ontem"))["error"]
    full = await run("my_item", id=mail_id)
    assert "3%" in full["text"]
    assert "inválido" in (await run("my_item", id="nada"))["error"]

    # acting: always asks, can't be skipped; the label says on what
    for name in ("draft_reply", "accept_meeting", "complete_task"):
        assert decide(TOOLS[name], {"id": "x"}).unskippable
    _, said = await TOOLS["draft_reply"].prepare(ctx, {"id": mail_id, "text": "Obrigado"})
    assert said == "Deixar nos rascunhos uma resposta a «Orçamento 2027»"
    fake.on("POST", f"{G}/messages/m1/createReply", {"id": "D1", "webLink": "https://outlook/D1"})
    out = await run("draft_reply", id=mail_id, text="Obrigado, Ana.")
    assert out["draft"] == "D1" and fake.calls[-1][2] == {"comment": "Obrigado, Ana."}
    assert "texto" in (await run("draft_reply", id=mail_id, text=" "))["error"]

    event_id = agenda["meetings"][0]["id"]
    fake.on("POST", f"{G}/events/e1/accept", {})
    assert (await run("accept_meeting", id=event_id))["answered"] == "accept"
    assert "response" in (await run("accept_meeting", id=event_id, response="talvez"))["error"]
    assert "não é um" in (await run("accept_meeting", id=mail_id))["error"]
    _, said = await TOOLS["accept_meeting"].prepare(ctx, {"id": event_id, "response": "decline"})
    assert said.startswith("Recusar «Comité")

    task_id = tasks["tasks"][0]["id"]
    fake.on("PATCH", f"{G}/todo/lists/L1/tasks/t1", {})
    assert (await run("complete_task", id=task_id))["completed"] is True
    assert (await run("my_tasks"))["tasks"] == []
    assert (await TOOLS["complete_task"].prepare(ctx, {"id": "nada"}))[1] == "Marcar como feita"

    # switched off: the agent sees none of it, and what it had can't be opened
    await client.patch(f"/connectors/accounts/{acc}", headers=auth, json={"enabled": False})
    assert "my_agenda" in await available.hidden(user_id)
    assert "não encontrei" in (await run("my_item", id=mail_id))["error"]


async def test_the_brief_and_the_alerts(settings, client, monkeypatch):
    skip_near_midnight()
    from tests.brief.test_brief import fake_world

    fake = install(monkeypatch)
    graph(fake)
    auth = await signup(client)
    user_id = uuid.UUID((await client.get("/auth/me", headers=auth)).json()["id"])
    acc = await account(settings, user_id)
    for sid in (await _syncs(acc)).values():
        await sync.run(settings, sid)
    fake_world(monkeypatch)
    await client.patch(
        "/me/settings", headers=auth, json={"brief": {"city": "Luanda", "interests": ["banca"]}}
    )
    brief = (await client.get("/me/brief", headers=auth)).json()
    keys = [s["key"] for s in brief["sections"]]
    assert keys[:3] == ["agenda", "inbox", "tasks"]
    agenda = brief["sections"][0]["items"][0]
    assert agenda["title"] == "Comité de crédito" and agenda["action"]["kind"] == "open_url"
    assert brief["sections"][2]["items"][0]["when"] == "atrasada"
    point = (await client.get(f"/me/brief/items/{agenda['id']}", headers=auth)).json()
    assert point["kind"] == "event" and point["location"] == "Sala 3"
    missing = await client.get(f"/me/brief/items/data:{uuid.uuid4()}", headers=auth)
    assert missing.status_code == 404
    evening = (await client.get("/me/brief/evening", headers=auth)).json()
    assert evening["sections"][-1]["items"][0]["title"] == "Amanhã cedo"

    # alerts: the meeting in 8 minutes and the important email, once each
    from src.brief import alerts

    assert await alerts.tick() >= 1
    assert await alerts.tick() == 0
    async with get_sessionmaker()() as db:
        notes = (
            await db.scalars(select(Notification).where(Notification.user_id == user_id))
        ).all()
    titles = {n.kind: n.title for n in notes}
    assert titles["meeting"].startswith("Reunião daqui a") and "Comité" in titles["meeting"]
    assert titles["email"] == "Chegou um email importante de Ana"

    # with the alerts off, nothing new
    async with get_sessionmaker()() as db:
        db.add(
            ConnectorItem(
                user_id=user_id,
                account_id=acc,
                source="calendar",
                ref="e9",
                kind="event",
                title="Outra",
                at=utcnow() + dt.timedelta(minutes=5),
            )
        )
        await db.commit()
    await client.patch("/me/settings", headers=auth, json={"brief": {"alerts": False}})
    assert await alerts.tick() == 0


async def test_delete_everything(settings, client, monkeypatch):
    fake = install(monkeypatch)
    graph(fake)
    auth = await signup(client)
    user_id = uuid.UUID((await client.get("/auth/me", headers=auth)).json()["id"])
    acc = await account(settings, user_id)
    for sid in (await _syncs(acc)).values():
        await sync.run(settings, sid)
    r = await client.post(f"/connectors/accounts/{acc}/sync", headers=auth)
    assert r.status_code == 200 and await _count(Job, Job.kind == "connector") == 5
    other = await signup(client, username="rui", email="rui@empresa.ao")
    assert (await client.delete(f"/connectors/accounts/{acc}", headers=other)).status_code == 404
    assert (await client.delete(f"/connectors/accounts/{acc}", headers=auth)).status_code == 204
    for model in (ConnectorAccount, ConnectorSync, ConnectorItem, ConnectorChunk):
        assert await _count(model) == 0
    assert (
        await client.patch(f"/connectors/accounts/{acc}", headers=auth, json={"enabled": True})
    ).status_code == 404


async def test_due_sources_become_jobs(settings, client, monkeypatch):
    install(monkeypatch)
    auth = await signup(client)
    user_id = uuid.UUID((await client.get("/auth/me", headers=auth)).json()["id"])
    acc = await account(settings, user_id)
    assert await sync.enqueue_due(settings) == 5
    assert await sync.enqueue_due(settings) == 0  # already queued
    async with get_sessionmaker()() as db:
        for s in (
            await db.scalars(select(ConnectorSync).where(ConnectorSync.account_id == acc))
        ).all():
            s.last_sync = utcnow()
        for j in (await db.scalars(select(Job))).all():
            j.status = "done"
        await db.commit()
    assert await sync.enqueue_due(settings) == 0  # read a moment ago
    later = utcnow() + dt.timedelta(minutes=settings.connector_sync_minutes + 1)
    assert await sync.enqueue_due(settings, later) == 5

    # the worker runs them
    from src.jobs import queue

    async def nothing(settings, sync_id):
        return 0

    monkeypatch.setattr(sync, "run", nothing)
    await queue.tick(settings, wait=True)
    async with get_sessionmaker()() as db:
        done = [j for j in (await db.scalars(select(Job))).all() if j.status == "done"]
    assert len(done) == 5 + min(5, settings.worker_concurrency)  # the earlier 5, and these
