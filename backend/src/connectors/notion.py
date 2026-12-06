"""Notion (OpenJarvis' notion.py): the pages shared with the user's internal integration,
newest edits first, with their text. Read again only what was edited since the last time.

    api(secret, options) / check(secret, options) / fetch(api, "notes", cursor)

The cursor is "<last edit kept>|<newest seen in this read>|<page cursor>": a read goes back
until the pages are older than the last edit already kept; the mark only moves at its end.
"""

from src.connectors.http import Api, Doc, Page, when

BASE = "https://api.notion.com/v1"
VERSION = {"Notion-Version": "2022-06-28"}
PER_PAGE = 25
MAX_BODY = 20_000


def api(secret: dict, options: dict | None = None) -> Api:
    return Api(secret.get("token", ""), BASE, VERSION)


async def check(secret: dict, options: dict) -> None:
    await api(secret).get("/users/me")


def _plain(rich: list[dict]) -> str:
    return "".join(r.get("plain_text", "") for r in rich or [])


def title_of(page: dict) -> str:
    for prop in (page.get("properties") or {}).values():
        if prop.get("type") == "title":
            return _plain(prop.get("title", []))
    return "(sem título)"


async def _text(api: Api, page_id: str) -> str:
    body = await api.get(f"/blocks/{page_id}/children", page_size=100)
    lines = []
    for block in body.get("results", []):
        content = block.get(block.get("type", ""), {}) or {}
        line = _plain(content.get("rich_text", []))
        if line:
            lines.append(("- " if "list" in block.get("type", "") else "") + line)
    return "\n".join(lines)[:MAX_BODY]


async def fetch(api: Api, source: str, cursor: str | None) -> Page:
    since, newest, start = ((cursor or "") + "||").split("|")[:3]
    query = {
        "filter": {"property": "object", "value": "page"},
        "sort": {"direction": "descending", "timestamp": "last_edited_time"},
        "page_size": PER_PAGE,
    }
    if start:
        query["start_cursor"] = start
    body = await api.post("/search", query)
    newest = max(newest, since)
    docs, older = [], False
    for page in body.get("results", []):
        edited = page.get("last_edited_time", "")
        if since and edited <= since:
            older = True
            break
        newest = max(newest, edited)
        docs.append(
            Doc(
                ref=page["id"],
                kind="note",
                title=title_of(page),
                body=await _text(api, page["id"]),
                at=when(edited),
                url=page.get("url", ""),
                meta={"archived": bool(page.get("archived"))},
                deleted=bool(page.get("archived")),
            )
        )
    more = bool(body.get("has_more")) and not older
    # mid-way: keep the old mark until the end, so nothing between is skipped
    if more:
        return Page(docs, f"{since}|{newest}|{body.get('next_cursor') or ''}", True)
    return Page(docs, f"{newest}||")
