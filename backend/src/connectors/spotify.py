"""Spotify (OpenJarvis' spotify.py): what the user listened to, after the last read.

api(token) / fetch(api, "music", cursor)   cursor: Spotify's "after" (milliseconds)
"""

from src.connectors.http import Api, Doc, Page, when

BASE = "https://api.spotify.com/v1"


def api(token: str) -> Api:
    return Api(token, BASE)


async def fetch(api: Api, source: str, cursor: str | None) -> Page:
    body = await api.get("/me/player/recently-played", limit=50, after=cursor or None)
    docs = []
    for item in body.get("items", []):
        track = item.get("track") or {}
        artists = ", ".join(a.get("name", "") for a in track.get("artists") or [])
        docs.append(
            Doc(
                ref=f"{track.get('id', '')}:{item.get('played_at', '')}",
                kind="track",
                title=f"{track.get('name', '')} — {artists}",
                who=artists,
                body=(track.get("album") or {}).get("name", ""),
                at=when(item.get("played_at")),
                url=(track.get("external_urls") or {}).get("spotify", ""),
            )
        )
    after = (body.get("cursors") or {}).get("after")
    return Page(docs, after or cursor)
