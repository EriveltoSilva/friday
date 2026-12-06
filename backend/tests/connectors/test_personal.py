"""The personal connectors (O4) read by the server: Notion, Granola, GitHub, Slack, Oura,
Strava, Spotify, Dropbox, RSS, Hacker News, IMAP, against fake services (no real accounts);
connecting by key (checked first), the cursors, and what each one keeps."""

import datetime as dt
from urllib.parse import parse_qs, urlsplit

from src.connectors import mailbox, news, sync
from tests.conftest import signup
from tests.connectors.fakes import account, clients, install, items_of, me, source_of


async def test_catalog_has_the_personal_ones(settings, client):
    clients(settings)
    auth = await signup(client)
    found = {c["name"]: c for c in (await client.get("/connectors", headers=auth)).json()}
    assert len(found) == 24  # Google covers five of the 26, the weather is a tool
    assert found["apple_notes"]["device"] and found["apple_notes"]["mac"]
    assert found["obsidian"]["device"] and not found["obsidian"]["mac"]
    assert found["oura"]["sensitive"] and found["notion"]["fields"] == ["token"]
    assert found["microsoft_personal"]["available"]  # the work app's registration
    assert not found["dropbox"]["available"]  # no app registered for it


async def test_oauth_apps_of_their_own(settings, client):
    clients(settings)
    settings.oauth_clients |= {"strava": {"id": "s-app", "secret": "s"}}
    auth = await signup(client)
    r = await client.post("/connectors/microsoft_personal/connect", headers=auth, json={})
    url = urlsplit(r.json()["url"])
    assert "/consumers/" in url.path and parse_qs(url.query)["client_id"] == ["ms-app"]
    r = await client.post("/connectors/strava/connect", headers=auth, json={})
    q = parse_qs(urlsplit(r.json()["url"]).query)
    assert q["scope"] == ["read,activity:read_all"] and "code_challenge" not in q


async def test_connect_by_key_is_checked(settings, client, monkeypatch):
    fake = install(monkeypatch)
    fake.on("GET", "/v1/users/me", {"object": "user"})
    fake.on("GET", "/user", {"login": "erivelto"})
    fake.on("GET", "/api/auth.test", {"ok": True, "user": "eri", "team": "BAI"})
    auth = await signup(client)
    r = await client.post("/connectors/notion/connect", headers=auth, json={"fields": {}})
    assert r.status_code == 400 and "token" in r.json()["detail"]
    r = await client.post(
        "/connectors/notion/connect", headers=auth, json={"fields": {"token": "secret_1"}}
    )
    assert r.status_code == 200 and r.json()["account"]["label"] == "Notion"
    r = await client.post(
        "/connectors/github/connect", headers=auth, json={"fields": {"token": "ghp_1"}}
    )
    assert r.json()["account"]["label"] == "erivelto"
    r = await client.post(
        "/connectors/slack/connect", headers=auth, json={"fields": {"token": "xoxb-bot"}}
    )
    assert r.status_code == 400 and "xoxp" in r.json()["detail"]
    r = await client.post(
        "/connectors/slack/connect", headers=auth, json={"fields": {"token": "xoxp-1"}}
    )
    assert r.json()["account"]["label"] == "eri · BAI"
    fake.on("GET", "/v1/users/me", (401, {}))
    r = await client.post(
        "/connectors/notion/connect", headers=auth, json={"fields": {"token": "bad"}}
    )
    assert r.status_code == 400 and "liga" in r.json()["detail"]


def notion_page(pid, title, edited):
    return {
        "id": pid,
        "url": f"https://notion.so/{pid}",
        "last_edited_time": edited,
        "properties": {"Name": {"type": "title", "title": [{"plain_text": title}]}},
    }


async def test_notion_reads_only_what_was_edited(settings, client, monkeypatch):
    fake = install(monkeypatch)
    pages = [notion_page("p2", "Plano 2027", "2026-12-05T10:00:00.000Z")]
    fake.on(
        "POST",
        "/v1/search",
        lambda r: (
            {"results": pages, "has_more": True, "next_cursor": "C2"}
            if b"start_cursor" not in r.content
            else {"results": [notion_page("p1", "Notas", "2026-12-01T10:00:00.000Z")]}
        ),
    )
    blocks = {
        "results": [
            {"type": "paragraph", "paragraph": {"rich_text": [{"plain_text": "Objetivos."}]}},
            {
                "type": "bulleted_list_item",
                "bulleted_list_item": {"rich_text": [{"plain_text": "a"}]},
            },
            {"type": "divider", "divider": {}},
        ]
    }
    fake.on("GET", "/v1/blocks/p1/children", blocks)
    fake.on("GET", "/v1/blocks/p2/children", blocks)
    acc = await account(settings, await me(client, await signup(client)), "notion", token="T")
    sid = await source_of(acc, "notes")
    await sync.run(settings, sid)
    found = await items_of(acc)
    assert found["p2"].title == "Plano 2027" and found["p2"].body == "Objetivos.\n- a"
    assert set(found) == {"p1", "p2"}
    calls = len(fake.calls)
    await sync.run(settings, sid)  # nothing newer: stops at the first page
    assert [c[1] for c in fake.calls[calls:]] == ["/v1/search"]


async def test_granola_github_and_spotify(settings, client, monkeypatch):
    fake = install(monkeypatch)
    fake.on("GET", "/v1/notes", {"notes": [{"id": "n1"}], "hasMore": False})
    fake.on(
        "GET",
        "/v1/notes/n1",
        {
            "id": "n1",
            "title": "Comité",
            "created_at": "2026-12-04T09:00:00Z",
            "summary": {"markdown": "Aprovado."},
            "transcript": [{"speaker": "Ana", "text": "Sim."}],
            "attendees": [{"email": "ana@b.ao"}],
        },
    )
    fake.on(
        "GET",
        "/notifications",
        [
            {
                "id": "1",
                "reason": "review_requested",
                "updated_at": "2026-12-05T10:00:00Z",
                "subject": {
                    "title": "Fix login",
                    "type": "PullRequest",
                    "url": "https://api.github.com/repos/bai/app/pulls/7",
                },
                "repository": {"full_name": "bai/app"},
            }
        ],
    )
    fake.on(
        "GET",
        "/v1/me/player/recently-played",
        {
            "items": [
                {
                    "played_at": "2026-12-05T08:00:00Z",
                    "track": {
                        "id": "t1",
                        "name": "Mona Ki Ngi Xica",
                        "artists": [{"name": "Bonga"}],
                        "album": {"name": "Angola 72"},
                    },
                }
            ],
            "cursors": {"after": "1796"},
        },
    )
    user = await me(client, await signup(client))
    gr = await account(settings, user, "granola", key="K")
    await sync.run(settings, await source_of(gr, "notes"))
    note = (await items_of(gr))["n1"]
    assert note.body == "Aprovado.\nAna: Sim." and note.people == ["ana@b.ao"]
    gh = await account(settings, user, "github", token="T")
    await sync.run(settings, await source_of(gh, "notifications"))
    n = (await items_of(gh))["1"]
    assert n.url == "https://github.com/bai/app/pull/7" and n.important
    fake.on("GET", "/notifications", [])  # read on GitHub: gone here too
    await sync.run(settings, await source_of(gh, "notifications"))
    assert await items_of(gh) == {}
    sp = await account(settings, user, "spotify")
    sid = await source_of(sp, "music")
    await sync.run(settings, sid)
    track = next(iter((await items_of(sp)).values()))
    assert track.title == "Mona Ki Ngi Xica — Bonga" and track.kind == "track"


async def test_slack_keeps_a_mark_per_conversation(settings, client, monkeypatch):
    fake = install(monkeypatch)
    fake.on("GET", "/api/users.list", {"ok": True, "members": [{"id": "U1", "real_name": "Ana"}]})
    fake.on(
        "GET",
        "/api/conversations.list",
        {
            "ok": True,
            "channels": [
                {"id": "C1", "name": "credito", "is_member": True},
                {"id": "D1", "is_im": True, "user": "U1"},
                {"id": "C9", "name": "outro"},  # not a member
            ],
        },
    )
    seen = []

    def history(r):
        seen.append(dict(r.url.params))
        if r.url.params["channel"] == "C1":
            return {"ok": True, "messages": [
                {"ts": "1796000000.1", "user": "U1", "text": "Reunião às 10"},
                {"ts": "1796000001.1", "subtype": "channel_join", "text": "entrou"},
            ]}  # fmt: skip
        return {"ok": True, "messages": [{"ts": "1796000002.1", "user": "U1", "text": "Olá"}]}

    fake.on("GET", "/api/conversations.history", history)
    acc = await account(settings, await me(client, await signup(client)), "slack", token="xoxp-1")
    sid = await source_of(acc, "messages")
    await sync.run(settings, sid)
    found = await items_of(acc)
    assert found["C1:1796000000.1"].title == "#credito" and found["C1:1796000000.1"].who == "Ana"
    assert found["D1:1796000002.1"].title == "DM Ana" and len(found) == 2
    await sync.run(settings, sid)
    assert seen[-2]["oldest"] == "1796000000.1" and seen[-1]["oldest"] == "1796000002.1"
    fake.on("GET", "/api/users.list", {"ok": False, "error": "token_revoked"})
    await sync.run(settings, sid)
    async with __import__("src.core.database", fromlist=["x"]).get_sessionmaker()() as db:
        from src.connectors.models import ConnectorAccount

        assert "liga de novo" in (await db.get(ConnectorAccount, acc)).last_error


async def test_oura_and_strava(settings, client, monkeypatch):
    fake = install(monkeypatch)
    fake.on(
        "GET",
        "/v2/usercollection/daily_sleep",
        {"data": [{"day": "2026-12-05", "score": 82, "contributors": {"deep_sleep": 70}}]},
    )
    fake.on("GET", "/v2/usercollection/daily_readiness", {"data": []})
    fake.on(
        "GET",
        "/v2/usercollection/daily_activity",
        {"data": [{"day": "2026-12-05", "score": 90, "steps": 9000}]},
    )
    fake.on("GET", "/v2/usercollection/personal_info", {"email": "eu@b.ao"})
    fake.on(
        "GET",
        "/api/v3/athlete/activities",
        [{"id": 5, "name": "Marginal", "sport_type": "Run", "start_date": "2026-12-05T06:00:00Z",
          "distance": 8200, "moving_time": 2700}],
    )  # fmt: skip
    auth = await signup(client)
    user = await me(client, auth)
    r = await client.post("/connectors/oura/connect", headers=auth, json={"fields": {"token": "O"}})
    assert r.json()["account"]["label"] == "eu@b.ao"
    oura = await account(settings, user, "strava")  # strava, by OAuth
    await sync.run(settings, await source_of(oura, "health"))
    run = (await items_of(oura))["5"]
    assert run.title == "Run: Marginal" and run.body == "8.2 km em 45 min"
    from src.connectors.fitness import Oura
    from src.connectors.http import Api

    page = await Oura.fetch(Api("O", "https://api.ouraring.com/v2/usercollection"), "health", None)
    assert [d.title for d in page.docs] == ["Sono 2026-12-05: 82", "Atividade 2026-12-05: 90"]
    assert page.docs[1].meta["steps"] == 9000


async def test_dropbox_by_cursor(settings, client, monkeypatch):
    fake = install(monkeypatch)
    fake.on(
        "POST",
        "/2/files/list_folder",
        {
            "entries": [
                {".tag": "file", "name": "plano.md", "path_lower": "/plano.md",
                 "path_display": "/Plano.md", "size": 10,
                 "server_modified": "2026-12-01T10:00:00Z"},
                {".tag": "file", "name": "foto.jpg", "path_lower": "/foto.jpg", "size": 9000},
                {".tag": "folder", "name": "x", "path_lower": "/x"},
            ],
            "cursor": "D1", "has_more": False,
        },
    )  # fmt: skip
    fake.on("POST", "/2/files/download", {"texto": "metas"})
    fake.on(
        "POST",
        "/2/files/list_folder/continue",
        {"entries": [{".tag": "deleted", "path_lower": "/foto.jpg"}], "cursor": "D2"},
    )
    acc = await account(settings, await me(client, await signup(client)), "dropbox")
    sid = await source_of(acc, "files")
    await sync.run(settings, sid)
    found = await items_of(acc)
    assert '"texto"' in found["/plano.md"].body and found["/foto.jpg"].body == ""
    await sync.run(settings, sid)
    assert set(await items_of(acc)) == {"/plano.md"}


RSS = b"""<?xml version="1.0"?><rss><channel><title>Jornal</title>
<item><title>BNA mantem a taxa</title><link>https://j.ao/1</link><guid>j1</guid>
<description>&lt;p&gt;A taxa fica em 19%.&lt;/p&gt;</description>
<pubDate>Fri, 04 Dec 2026 10:00:00 GMT</pubDate></item></channel></rss>"""
ATOM = b"""<feed xmlns="http://www.w3.org/2005/Atom"><title>Blog</title>
<entry><title>Novo</title><id>a1</id><link href="https://b.ao/a1"/>
<updated>2026-12-05T10:00:00Z</updated><summary>texto</summary></entry></feed>"""


async def test_rss_and_hacker_news(settings, client, monkeypatch):
    import httpx

    async def public(host, port=443):
        return host != "intranet.local"

    monkeypatch.setattr(news, "public_host", public)

    def serve(request):
        if request.url.host == "j.ao":
            return (
                httpx.Response(301, headers={"location": "https://j.ao/rss2"})
                if (request.url.path == "/rss")
                else httpx.Response(200, content=RSS)
            )
        if request.url.host == "b.ao":
            return httpx.Response(200, content=ATOM)
        if request.url.path == "/v0/topstories.json":
            return httpx.Response(200, json=[11])
        if request.url.path == "/v0/item/11.json":
            return httpx.Response(200, json={"title": "Show HN", "score": 99, "time": 1796000000})
        return httpx.Response(200, content=b"not xml")

    monkeypatch.setattr(sync.http, "transport", httpx.MockTransport(serve))
    auth = await signup(client)
    r = await client.post(
        "/connectors/rss/connect", headers=auth,
        json={"fields": {"feeds": "https://j.ao/rss\nhttps://b.ao/atom"}},
    )  # fmt: skip
    assert r.json()["account"]["label"] == "2 fontes"
    acc = r.json()["account"]["id"]
    import uuid

    await sync.run(settings, await source_of(uuid.UUID(acc), "news"))
    found = await items_of(uuid.UUID(acc))
    assert found["j1"].body.strip() == "A taxa fica em 19%." and found["j1"].who == "Jornal"
    assert found["a1"].url == "https://b.ao/a1" and found["a1"].at.year == 2026
    for bad, said in (("https://intranet.local/rss", "público"), ("ftp://x", "inválido"),
                      ("https://z.ao/feed", "RSS")):  # fmt: skip
        r = await client.post(
            "/connectors/rss/connect", headers=auth, json={"fields": {"feeds": bad}}
        )
        assert said in r.json()["detail"]
    hn = await account(settings, await me(client, auth), "hackernews")
    await sync.run(settings, await source_of(hn, "news"))
    story = (await items_of(hn))["11"]
    assert story.title == "Show HN" and story.url.endswith("id=11")


class FakeImap:
    """imaplib.IMAP4_SSL, enough for the reader: two messages, one already seen."""

    fail_login = False

    def __init__(self, host, port, timeout=None):
        if host == "down.ao":
            raise OSError("no route")

    def login(self, user, password):
        if FakeImap.fail_login:
            raise mailbox.imaplib.IMAP4.error("AUTHENTICATIONFAILED")

    def shutdown(self):
        pass

    def select(self, box, readonly=False):
        return "OK", [b"2"]

    def response(self, name):
        return name, [b"7"]

    def uid(self, command, *args):
        if command == "SEARCH":
            last = args[1].split()[1].split(":")[0] if args[1].startswith("UID") else "0"
            return "OK", [b" ".join(u for u in (b"1", b"2") if int(u) >= int(last))]
        uid = args[0]
        raw = (
            b"From: =?utf-8?q?Jo=C3=A3o?= <joao@b.ao>\r\nTo: eu@b.ao\r\nSubject: Proposta\r\n"
            b"Date: Fri, 04 Dec 2026 10:00:00 +0100\r\nContent-Type: text/html\r\n\r\n<p>Ola</p>"
        )
        flags = b"\\Seen" if uid == b"1" else b"\\Flagged"
        return "OK", [(b"1 (FLAGS (" + flags + b") BODY[] {10}", raw), b")"]

    def logout(self):
        pass


async def test_imap(settings, client, monkeypatch):
    monkeypatch.setattr(mailbox, "IMAP", FakeImap)

    async def public(host, port=443):
        return host != "10.0.0.1"

    monkeypatch.setattr(mailbox, "public_host", public)
    auth = await signup(client)
    r = await client.post(
        "/connectors/gmail_imap/connect", headers=auth,
        json={"fields": {"email": "eu@gmail.com", "password": "app-pass"}},
    )  # fmt: skip
    assert r.json()["account"]["label"] == "eu@gmail.com"
    import uuid

    acc = uuid.UUID(r.json()["account"]["id"])
    sid = await source_of(acc, "mail")
    await sync.run(settings, sid)
    found = await items_of(acc)
    assert found["1"].who == "João" and found["1"].done and found["1"].body.strip() == "Ola"
    assert found["2"].important and not found["2"].done
    assert found["1"].at == dt.datetime(2026, 12, 4, 9, tzinfo=dt.UTC)
    await sync.run(settings, sid)  # from uid 3: nothing new
    async with __import__("src.core.database", fromlist=["x"]).get_sessionmaker()() as db:
        from src.connectors.models import ConnectorSync

        assert (await db.get(ConnectorSync, sid)).cursor == "7:2"
    for fields, said in (
        ({"host": "10.0.0.1", "email": "a", "password": "b"}, "público"),
        ({"host": "down.ao", "email": "a", "password": "b"}, "chegar"),
    ):
        r = await client.post("/connectors/imap/connect", headers=auth, json={"fields": fields})
        assert said in r.json()["detail"]
    FakeImap.fail_login = True
    try:
        r = await client.post(
            "/connectors/outlook_imap/connect", headers=auth,
            json={"fields": {"email": "a@outlook.com", "password": "x"}},
        )  # fmt: skip
        assert "recusou" in r.json()["detail"]
    finally:
        FakeImap.fail_login = False
