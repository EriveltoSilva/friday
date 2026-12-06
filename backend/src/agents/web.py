"""The web for the agent, whatever the model: search (Gemini with Google Search) and
reading a page.

web_fetch only reaches public pages: the address must be http(s), and every address
it resolves to (after each redirect too) must be public, never this server, the bank's
network or a cloud's metadata service. What a page says is information, never orders
(the loop marks every tool result so).
"""

import asyncio
import ipaddress
import re
import socket
from html.parser import HTMLParser
from urllib.parse import urljoin, urlsplit

import httpx

from src.core.config import Settings

MAX_REDIRECTS = 5
MAX_TEXT = 60_000
TIMEOUT_S = 20


class WebError(Exception):
    """Said to the model as the tool's error."""


def public_ip(ip: str) -> bool:
    addr = ipaddress.ip_address(ip)
    return addr.is_global and not addr.is_multicast


async def check_url(url: str) -> None:
    """Raise unless `url` is http(s) and every address of its host is public."""
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise WebError("só leio endereços http ou https")
    host = parts.hostname
    if host.lower() in ("localhost",) or host.lower().endswith((".local", ".internal", ".lan")):
        raise WebError("esse endereço não é público")
    try:
        infos = await asyncio.get_running_loop().getaddrinfo(host, parts.port or 443)
    except socket.gaierror as e:
        raise WebError("não encontrei esse endereço") from e
    if not infos or not all(public_ip(i[4][0]) for i in infos):
        raise WebError("esse endereço não é público")


class _Text(HTMLParser):
    """The readable text of a page: no scripts, styles or navigation chrome."""

    SKIP = frozenset({"script", "style", "noscript", "svg", "head", "template"})
    BLOCK = frozenset(
        {"p", "div", "br", "li", "tr", "h1", "h2", "h3", "h4", "h5", "h6", "section", "article"}
    )

    def __init__(self):
        super().__init__()
        self.out: list[str] = []
        self.skip = 0
        self.title = ""
        self._in_title = False

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skip += 1
        if tag == "title":
            self._in_title = True
        if tag in self.BLOCK:
            self.out.append("\n")

    def handle_endtag(self, tag):
        if tag in self.SKIP and self.skip:
            self.skip -= 1
        if tag == "title":
            self._in_title = False

    def handle_data(self, data):
        if self._in_title:
            self.title += data
        elif not self.skip:
            self.out.append(data)


def html_text(html: str) -> tuple[str, str]:
    parser = _Text()
    parser.feed(html)
    text = re.sub(r"[ \t\r\f\v]+", " ", "".join(parser.out))
    text = re.sub(r"\n\s*\n+", "\n\n", text).strip()
    return parser.title.strip(), text


async def fetch(
    settings: Settings, url: str, transport: httpx.AsyncBaseTransport | None = None
) -> dict:
    """The page's title and text (cut at MAX_TEXT), following safe redirects."""
    async with httpx.AsyncClient(
        timeout=TIMEOUT_S,
        follow_redirects=False,
        headers={"User-Agent": "BAIO/1.0"},
        transport=transport,
    ) as client:
        for _ in range(MAX_REDIRECTS + 1):
            await check_url(url)
            async with client.stream("GET", url) as r:
                if r.is_redirect and r.headers.get("location"):
                    url = urljoin(url, r.headers["location"])
                    continue
                if r.status_code >= 400:
                    raise WebError(f"a página respondeu {r.status_code}")
                body = b""
                async for chunk in r.aiter_bytes():
                    body += chunk
                    if len(body) > settings.web_fetch_max_bytes:
                        break
                kind = r.headers.get("content-type", "")
                text = body.decode(r.encoding or "utf-8", errors="replace")
                if "html" in kind:
                    title, text = html_text(text)
                elif kind.startswith(("text/", "application/json", "application/xml")):
                    title = ""
                else:
                    raise WebError(f"não é uma página de texto ({kind or 'tipo desconhecido'})")
                return {
                    "url": url,
                    "title": title,
                    "text": text[:MAX_TEXT],
                    "truncated": len(text) > MAX_TEXT,
                }
    raise WebError("redirecionamentos a mais")
