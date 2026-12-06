"""Granola (OpenJarvis' granola.py): meeting notes, with the summary and the transcript.

    api(secret, options) / check(secret, options) / fetch(api, "notes", cursor)

The cursor is "<created after>|<page cursor>": only the notes made since the last read.
"""

from src.connectors.http import Api, Doc, Page, when

BASE = "https://public-api.granola.ai"
MAX_BODY = 20_000


def api(secret: dict, options: dict | None = None) -> Api:
    return Api(secret.get("key", ""), BASE)


async def check(secret: dict, options: dict) -> None:
    await api(secret).get("/v1/notes", page_size=1)


def note(n: dict) -> Doc:
    parts = [((n.get("summary") or {}).get("markdown") or "")]
    for turn in n.get("transcript") or []:
        parts.append(f"{turn.get('speaker') or turn.get('source') or '?'}: {turn.get('text', '')}")
    people = [a.get("email", "") for a in n.get("attendees") or [] if a.get("email")]
    return Doc(
        ref=n["id"], kind="note", title=n.get("title") or "(reunião)",
        body="\n".join(p for p in parts if p)[:MAX_BODY], people=people,
        at=when(n.get("created_at")), meta={"meeting": True},
    )  # fmt: skip


async def fetch(api: Api, source: str, cursor: str | None) -> Page:
    since, _, page = (cursor or "").partition("|")
    body = await api.get(
        "/v1/notes", page_size=30, cursor=page or None, created_after=since or None
    )
    docs, newest = [], since
    for summary in body.get("notes", []):
        full = await api.get(f"/v1/notes/{summary['id']}", include="transcript")
        docs.append(note(full))
        newest = max(newest, full.get("created_at", ""))
    more = bool(body.get("hasMore"))
    return Page(docs, f"{since}|{body.get('cursor') or ''}" if more else f"{newest}|", more)
