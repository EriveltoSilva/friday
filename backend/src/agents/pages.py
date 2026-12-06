"""Web pages the agent makes: one complete index.html, CSS and JS inside, checked before
it is delivered. The page is shown only in a sandboxed frame (no access to the user's
session); nothing it loads from outside would work there, so it must not need any.

    check_page(html) -> list of problems, in plain words ([] = good to deliver)
"""

import re
from html.parser import HTMLParser

MAX_PAGE = 2_000_000
REQUIRED = ("html", "head", "body", "title")


class _Tags(HTMLParser):
    def __init__(self):
        super().__init__()
        self.seen: set[str] = set()
        self.open = {"script": 0, "style": 0}
        self.outside: list[str] = []
        self.viewport = False

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        self.seen.add(tag)
        if tag in self.open:
            self.open[tag] += 1
        src = a.get("src") if tag in ("script", "img", "iframe") else None
        if tag == "link" and "stylesheet" in (a.get("rel") or ""):
            src = a.get("href")
        if src and re.match(r"^(https?:)?//", src) and tag != "img":
            self.outside.append(src)
        if tag == "meta" and (a.get("name") or "").lower() == "viewport":
            self.viewport = True

    def handle_endtag(self, tag):
        if tag in self.open:
            self.open[tag] -= 1


def check_page(html: str) -> list[str]:
    problems = []
    if len(html.encode()) > MAX_PAGE:
        problems.append("a página é grande demais (mais de 2 MB)")
    if not re.match(r"\s*<!doctype html", html, re.IGNORECASE):
        problems.append("falta <!DOCTYPE html> no início")
    tags = _Tags()
    tags.feed(html)
    tags.close()
    missing = [t for t in REQUIRED if t not in tags.seen]
    if missing:
        problems.append("faltam as etiquetas " + ", ".join(f"<{t}>" for t in missing))
    for tag, n in tags.open.items():
        if n:
            problems.append(f"um <{tag}> não está fechado")
    for src in tags.outside[:3]:
        problems.append(f"carrega {src} de fora: põe o CSS e o JS dentro da página")
    if not tags.viewport:
        problems.append('falta <meta name="viewport"> (para se ver bem no telemóvel)')
    return problems
