"""The connectors read on the user's PC (the desktop app sends what it read), and the public
holidays (Angola worked out here; others from Nager.Date, faked)."""

import datetime as dt
import uuid

import httpx

from src.agents.tools import TOOLS, ToolContext
from src.brief import holidays
from src.connectors import sync
from src.connectors.models import ConnectorSync
from src.core.database import get_sessionmaker
from src.jobs.models import Job
from tests.conftest import signup
from tests.connectors.fakes import account, items_of, me


def note(ref, title="Nota", **kw):
    return {"ref": ref, "title": title, "body": kw.pop("body", "texto"), **kw}


async def test_device_connectors_come_from_the_desktop(settings, client):
    auth = await signup(client)
    r = await client.post("/connectors/apple_notes/connect", headers=auth, json={})
    assert r.status_code == 400 and "num Mac" in r.json()["detail"]
    r = await client.post("/connectors/obsidian/connect", headers=auth, json={})
    assert "no teu PC" in r.json()["detail"]
    r = await client.post(
        "/connectors/obsidian/connect", headers=auth,
        json={"device": "PC-ANA", "fields": {"folder": "C:/Cofre"}},
    )  # fmt: skip
    acc = r.json()["account"]
    assert acc["label"] == "PC-ANA · C:/Cofre" and acc["syncs"][0]["source"] == "notes"
    async with get_sessionmaker()() as db:
        assert (await db.scalar(__import__("sqlalchemy").select(Job.id))) is None  # no job
    url = f"/connectors/accounts/{acc['id']}"
    r = await client.post(f"{url}/push", headers=auth, json={
        "source": "notes",
        "items": [note("a.md", "Plano", at="2026-12-05T10:00:00Z"), note("b.md")],
    })  # fmt: skip
    assert r.json() == {"kept": 2, "removed": 0}
    r = await client.post(f"{url}/push", headers=auth, json={
        "source": "notes", "items": [note("a.md", "Plano")], "keep_only": ["a.md"],
    })  # fmt: skip
    assert r.json() == {"kept": 1, "removed": 1}  # a.md changed (no date now); b.md is gone
    found = await items_of(uuid.UUID(acc["id"]))
    assert set(found) == {"a.md"} and found["a.md"].kind == "note"
    listed = (await client.get("/connectors", headers=auth)).json()
    obsidian = next(c for c in listed if c["name"] == "obsidian")
    assert obsidian["account"]["syncs"][0]["items"] == 1
    assert obsidian["account"]["syncs"][0]["last_sync"]
    r = await client.post(f"{url}/push", headers=auth, json={"source": "mail", "items": []})
    assert r.status_code == 400 and "não tem" in r.json()["detail"]
    r = await client.post(f"{url}/sync", headers=auth)
    assert r.status_code == 400 and "desktop" in r.json()["detail"]
    r = await client.post(
        f"{url}/push", headers=auth, json={"source": "notes", "items": [], "keep_only": []}
    )
    assert r.json()["removed"] == 1  # an empty folder: nothing left
    await client.patch(url, headers=auth, json={"enabled": False})
    r = await client.post(
        f"{url}/push", headers=auth, json={"source": "notes", "items": [note("c")]}
    )
    assert r.json() == {"kept": 0, "removed": 0}  # off: nothing kept
    assert await sync.enqueue_due(settings) == 0  # never queued for the server


async def test_push_only_to_device_ones(settings, client):
    auth = await signup(client)
    acc = await account(settings, await me(client, auth), "notion", token="T")
    r = await client.post(
        f"/connectors/accounts/{acc}/push", headers=auth, json={"source": "notes", "items": []}
    )
    assert r.status_code == 400 and "servidor" in r.json()["detail"]
    other = await signup(client, "rui", "rui@b.ao")
    r = await client.post(
        f"/connectors/accounts/{acc}/push", headers=other, json={"source": "notes", "items": []}
    )
    assert r.status_code == 404
    async with get_sessionmaker()() as db:
        assert await db.scalar(
            __import__("sqlalchemy").select(ConnectorSync.id).where(ConnectorSync.account_id == acc)
        )


def test_angola_holidays():
    assert holidays.easter(2026) == dt.date(2026, 4, 5)
    assert holidays.easter(2027) == dt.date(2027, 3, 28)
    days = dict(holidays.angola(2026))
    assert days[dt.date(2026, 2, 17)] == "Carnaval"
    assert days[dt.date(2026, 4, 3)] == "Sexta-Feira Santa"
    assert days[dt.date(2026, 11, 11)] == "Dia da Independência Nacional"
    assert len(days) == 12


async def test_other_countries_and_the_tool(settings, client, monkeypatch):
    def serve(request):
        if "/PT" in request.url.path:
            return httpx.Response(200, json=[
                {"date": "2026-06-10", "localName": "Dia de Portugal", "global": True},
                {"date": "2026-06-13", "localName": "Santo António", "global": False},
            ])  # fmt: skip
        if "/XX" in request.url.path:
            return httpx.Response(404)
        raise httpx.ConnectError("down")

    real = httpx.AsyncClient
    monkeypatch.setattr(
        holidays.httpx, "AsyncClient", lambda **kw: real(transport=httpx.MockTransport(serve), **kw)
    )
    holidays._cache.clear()
    assert await holidays.of_year(2026, "PT") == [(dt.date(2026, 6, 10), "Dia de Portugal")]
    assert await holidays.on(dt.date(2026, 6, 10), "pt") == "Dia de Portugal"
    assert await holidays.on(dt.date(2026, 6, 10), "XX") == ""
    try:
        await holidays.of_year(2026, "BR")
        raise AssertionError
    except holidays.HolidayError as e:
        assert "não respondeu" in str(e)

    tool = TOOLS["holidays"]
    user = await me(client, await signup(client))
    ctx = ToolContext(settings=settings, user_id=user, chat_id=None)
    out = await tool.run(ctx, {"year": 2026})
    assert out["country"] == "AO" and len(out["holidays"]) == 12
    assert (await tool.run(ctx, {"country": "XX"}))["error"]


async def test_the_brief_says_a_holiday(settings, client, monkeypatch):
    from src.brief import connected
    from src.brief.sources import BriefContext
    from src.identity.schemas import BriefSettings

    user = await me(client, await signup(client))
    from zoneinfo import ZoneInfo

    ctx = BriefContext(
        settings, user, "Ana", BriefSettings(), ZoneInfo("Africa/Luanda"), dt.date(2026, 11, 10)
    )
    found = await connected.today(ctx)
    assert [i.title for i in found["agenda"]] == ["Feriado: Dia da Independência Nacional"]
    assert found["agenda"][0].when == "amanhã"


async def test_the_brief_news_starts_with_my_feeds(settings, client):
    from zoneinfo import ZoneInfo

    from src.brief import sources
    from src.identity.schemas import BriefSettings

    auth = await signup(client)
    user = await me(client, auth)
    r = await client.post(
        "/connectors/obsidian/connect", headers=auth, json={"device": "PC"}
    )  # any account will do: the item is what matters
    acc = r.json()["account"]["id"]
    from src.connectors.models import ConnectorItem

    async with get_sessionmaker()() as db:
        db.add(ConnectorItem(
            user_id=user, account_id=uuid.UUID(acc), source="news", ref="n1", kind="news",
            title="BNA mantém a taxa", who="Jornal", url="https://j.ao/1",
            at=dt.datetime.now(dt.UTC), sha256="x",
        ))  # fmt: skip
        await db.commit()
    ctx = sources.BriefContext(
        settings, user, "Ana", BriefSettings(), ZoneInfo("Africa/Luanda"), dt.date.today()
    )
    found = await sources.news(ctx)
    assert [i.title for i in found] == ["BNA mantém a taxa"] and found[0].action.target
