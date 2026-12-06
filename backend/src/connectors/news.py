"""The world: news from the RSS/Atom feeds the user chose (OpenJarvis' news_rss.py) and
Hacker News' top stories (hackernews.py). Every read is the whole of what they show now
(full): the stories that left the feed leave the index too.

    Rss:  api(secret, options)  options["feeds"]: one address per line; public ones only
    HackerNews: api(...)        the top TOP stories
"""

import datetime as dt
import email.utils
import re
from urllib.parse import urljoin, urlsplit

import defusedxml.ElementTree as ET

from src.connectors import http
from src.connectors.http import ConnectorError, Doc, Page, when
from src.core.addresses import public_host

PER_FEED = 20
MAX_FEEDS = 20
TOP = 30
HN = "https://hacker-news.firebaseio.com/v0"


async def get_public(url: str, hops: int = 3) -> bytes:
    """A public address only, each redirect checked (never a machine inside the network)."""
    for _ in range(hops + 1):
        parts = urlsplit(url)
        if parts.scheme not in ("http", "https") or not parts.hostname:
            raise ConnectorError(f"endereço inválido: {url[:100]}")
        if await public_host(parts.hostname, parts.port or 443) is not True:
            raise ConnectorError(f"{parts.hostname} não é um endereço público")
        async with http.client() as c:
            r = await c.get(url, headers={"User-Agent": "BAIO-reader/1.0"})
        if r.is_redirect and r.headers.get("location"):
            url = urljoin(url, r.headers["location"])
            continue
        if r.status_code >= 400:
            raise ConnectorError(f"{parts.hostname} respondeu {r.status_code}")
        return r.content
    raise ConnectorError("demasiados redirecionamentos")


def feeds_of(options: dict) -> list[str]:
    return [f.strip() for f in re.split(r"[\s,]+", options.get("feeds", "")) if f.strip()][
        :MAX_FEEDS
    ]


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _child(node, name: str) -> str:
    for c in node:
        if _local(c.tag) == name:
            return (c.text or "").strip() or c.attrib.get("href", "")
    return ""


def parse(data: bytes, feed: str) -> list[Doc]:
    try:
        root = ET.fromstring(data)
    except ET.ParseError as e:
        raise ConnectorError(f"{urlsplit(feed).hostname}: não é um RSS/Atom") from e
    channel = _child(root.find("channel") if root.find("channel") is not None else root, "title")
    docs = []
    for node in [n for n in root.iter() if _local(n.tag) in ("item", "entry")][:PER_FEED]:
        link = _child(node, "link")
        summary = _child(node, "description") or _child(node, "summary") or _child(node, "content")
        published = _child(node, "pubDate") or _child(node, "published") or _child(node, "updated")
        try:
            at = when(published) or email.utils.parsedate_to_datetime(published)
        except (TypeError, ValueError):
            at = None
        if at and at.tzinfo is None:
            at = at.replace(tzinfo=dt.UTC)
        docs.append(
            Doc(
                ref=_child(node, "guid") or _child(node, "id") or link,
                kind="news",
                title=_child(node, "title"),
                body=re.sub(r"<[^>]+>", " ", summary)[:4000],
                who=channel,
                at=at,
                url=link,
                meta={"feed": feed},
            )
        )
    return docs


class Rss:
    @staticmethod
    def api(secret: dict, options: dict) -> list[str]:
        return feeds_of(options)

    @staticmethod
    async def check(secret: dict, options: dict) -> None:
        feeds = feeds_of(options)
        if not feeds:
            raise ConnectorError("indica pelo menos um endereço RSS")
        parse(await get_public(feeds[0]), feeds[0])
        options["host"] = f"{len(feeds)} fontes"

    @staticmethod
    async def fetch(feeds: list[str], source: str, cursor: str | None) -> Page:
        docs = []
        for feed in feeds:
            docs += parse(await get_public(feed), feed)
        return Page(docs, full=True)


class HackerNews:
    @staticmethod
    def api(secret: dict, options: dict) -> http.Api:
        return http.Api("", HN)

    @staticmethod
    async def fetch(api: http.Api, source: str, cursor: str | None) -> Page:
        ids = (await api.request("GET", "/topstories.json"))[:TOP]
        docs = []
        for rank, story_id in enumerate(ids, 1):
            s = await api.request("GET", f"/item/{story_id}.json") or {}
            docs.append(
                Doc(
                    ref=str(story_id),
                    kind="news",
                    title=s.get("title", ""),
                    who="Hacker News",
                    body=f"{s.get('score', 0)} pontos, {s.get('descendants', 0)} comentários",
                    at=dt.datetime.fromtimestamp(s.get("time", 0), dt.UTC),
                    url=s.get("url") or f"https://news.ycombinator.com/item?id={story_id}",
                    meta={"rank": rank, "score": s.get("score", 0)},
                )
            )
        return Page(docs, full=True)
