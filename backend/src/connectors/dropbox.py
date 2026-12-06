"""Dropbox (OpenJarvis' dropbox.py): the user's files, by list_folder and its cursor
(changes only after the first read); small text files read inside.

    api(token) / fetch(api, "files", cursor)
"""

import json

from src.connectors import http
from src.connectors.http import Api, Doc, Page, when

BASE = "https://api.dropboxapi.com/2"
CONTENT = "https://content.dropboxapi.com/2"
TEXT = (".md", ".txt", ".markdown", ".csv")
MAX_TEXT = 100_000  # bytes read inside a file
READS = 20  # file contents read per page


def api(token: str) -> Api:
    return Api(token, BASE)


async def _content(api: Api, path: str) -> str:
    headers = {**api.headers, "Dropbox-API-Arg": json.dumps({"path": path})}
    async with http.client() as c:
        r = await c.post(CONTENT + "/files/download", headers=headers)
    return r.content[:MAX_TEXT].decode("utf-8", "replace") if r.status_code == 200 else ""


async def fetch(api: Api, source: str, cursor: str | None) -> Page:
    if cursor:
        body = await api.post("/files/list_folder/continue", {"cursor": cursor})
    else:
        body = await api.post("/files/list_folder", {"path": "", "recursive": True, "limit": 500})
    docs, reads = [], 0
    for e in body.get("entries", []):
        tag, path = e.get(".tag"), e.get("path_lower", "")
        if tag == "deleted":
            docs.append(Doc(ref=path, kind="file", deleted=True))
        elif tag == "file":
            text = ""
            if path.endswith(TEXT) and e.get("size", 0) <= MAX_TEXT and reads < READS:
                text, reads = await _content(api, path), reads + 1
            docs.append(
                Doc(
                    ref=path,
                    kind="file",
                    title=e.get("name", ""),
                    body=text,
                    at=when(e.get("server_modified")),
                    url="https://www.dropbox.com/home" + e.get("path_display", ""),
                    meta={"size": e.get("size", 0), "path": e.get("path_display", "")},
                )
            )
    return Page(docs, body.get("cursor"), bool(body.get("has_more")))
