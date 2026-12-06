"""Installing procedures from a link (administrators only): a GitHub repository, folder or
SKILL.md file, a skills.sh page, `owner/repo`, or `npx skills add owner/repo`.

    fetch(source, pick) -> Found(skills=[...], choices=[...])

Only github.com / raw.githubusercontent.com / api.github.com / skills.sh are reached, so a
link can't point the server at the bank's network. A skill folder brings its text files
(references, templates), at most MAX_FILES and MAX_BYTES in all; images and binaries
stay behind. Screening happens when they are saved (services.write_version).
"""

import re
import urllib.parse
from dataclasses import dataclass, field

import httpx

from src.core.exceptions import BadRequestException, UpstreamException

MAX_FILES, MAX_BYTES, MAX_SKILL_MD = 40, 600_000, 60_000
HOSTS = {"github.com", "raw.githubusercontent.com", "api.github.com", "skills.sh"}
TEXT = re.compile(
    r"(^|/)(LICENSE|README)$|\.(md|markdown|txt|json|ya?ml|toml|csv|xml|html?|css|js|ts|py|sh|"
    r"sql|ini|cfg)$",
    re.I,
)
SKILL_MD = re.compile(r"(^|/)SKILL\.md$", re.I)


@dataclass
class Fetched:
    name: str
    description: str
    body: str
    files: dict[str, str]
    source: str


@dataclass
class Found:
    skills: list[Fetched] = field(default_factory=list)
    choices: list[str] = field(default_factory=list)


@dataclass
class Source:
    owner: str
    repo: str
    ref: str | None = None
    dir: str = ""
    pick: str | None = None


def parse_source(text: str) -> Source:
    s = re.sub(r"^npx\s+(-y\s+)?skills(@\S+)?\s+add\s+", "", text.strip(), flags=re.I).split()[0]
    short = re.fullmatch(r"([\w.-]+)/([\w.-]+?)(?:\.git)?(?:@([\w.-]+))?", s)
    if short and short.group(1).lower() not in ("github.com", "skills.sh", "www.github.com"):
        return Source(short.group(1), short.group(2), pick=short.group(3))
    if not s.startswith("http"):
        s = "https://" + s
    url = urllib.parse.urlparse(s)
    host = (url.hostname or "").lower().removeprefix("www.")
    if url.scheme != "https" or host not in HOSTS:
        raise BadRequestException("só instalo de github.com ou skills.sh")
    parts = [urllib.parse.unquote(p) for p in url.path.split("/") if p]
    if host == "github.com" and len(parts) >= 2:
        owner, repo, rest = parts[0], parts[1].removesuffix(".git"), parts[2:]
        if len(rest) >= 2 and rest[0] in ("tree", "blob"):
            path = rest[2:]
            if rest[0] == "blob" and path and SKILL_MD.search("/".join(path)):
                path = path[:-1]
            return Source(owner, repo, rest[1], "/".join(path))
        return Source(owner, repo)
    if host == "raw.githubusercontent.com" and len(parts) >= 4:
        return Source(parts[0], parts[1], parts[2], "/".join(parts[3:-1]))
    if host == "skills.sh" and len(parts) >= 2:
        return Source(parts[0], parts[1], pick=parts[2] if len(parts) > 2 else None)
    raise BadRequestException("não percebi esse endereço de procedimento")


async def _get(url: str, json: bool = False):
    """GET from an allowed host (redirects too), with a time limit and a size cap."""
    async with httpx.AsyncClient(timeout=15, follow_redirects=False) as http:
        for _ in range(4):
            host = (urllib.parse.urlparse(url).hostname or "").lower()
            if host not in HOSTS:
                raise BadRequestException("o endereço levou para fora do GitHub")
            r = await http.get(url, headers={"User-Agent": "BAIO"})
            if r.is_redirect and "location" in r.headers:
                url = urllib.parse.urljoin(url, r.headers["location"])
                continue
            if r.status_code == 404:
                raise BadRequestException("não encontrei nada nesse endereço")
            if r.status_code in (403, 429):
                raise UpstreamException("o GitHub está a limitar pedidos; tenta daqui a pouco")
            if r.is_error:
                raise UpstreamException(f"o GitHub respondeu {r.status_code}")
            if len(r.content) > MAX_BYTES:
                raise BadRequestException("o ficheiro é grande demais para um procedimento")
            return r.json() if json else r.text
    raise UpstreamException("redirecionamentos a mais")


def parse_skill_md(text: str, fallback: str) -> tuple[str, str, str]:
    """SKILL.md -> (name, description, steps): the front matter, then the steps."""
    m = re.match(r"^---\r?\n(.*?)\r?\n---\r?\n?(.*)$", text, re.S)
    head: dict[str, str] = {}
    if m:
        lines = m.group(1).splitlines()
        i = 0
        while i < len(lines):
            kv = re.match(r"^([a-z_-]+):\s*(.*)$", lines[i], re.I)
            if kv:
                value = kv.group(2).strip()
                if re.fullmatch(r"[>|][-+]?", value):  # a YAML block on the lines below
                    more = []
                    while i + 1 < len(lines) and (lines[i + 1].startswith(" ") or not lines[i + 1]):
                        i += 1
                        more.append(lines[i].strip())
                    value = " ".join(more)
                head[kv.group(1).lower()] = value.strip().strip("\"'")
            i += 1
    body = (m.group(2) if m else text).strip()
    name = " ".join((head.get("name") or fallback).split())[:60]
    return name, " ".join(head.get("description", "").split())[:200], body


async def fetch(source: str, pick: str | None = None) -> Found:
    src = parse_source(source)
    pick = pick or src.pick
    base = f"https://api.github.com/repos/{src.owner}/{src.repo}"
    ref = src.ref or (await _get(base, json=True)).get("default_branch", "main")
    tree = await _get(f"{base}/git/trees/{urllib.parse.quote(ref)}?recursive=1", json=True)
    paths = [t["path"] for t in tree.get("tree", []) if t.get("type") == "blob"]
    inside = [p for p in paths if not src.dir or p.startswith(src.dir.rstrip("/") + "/")]
    folders = sorted(
        {p.rsplit("/", 1)[0] if "/" in p else "" for p in inside if SKILL_MD.search(p)}
    )
    if not folders:
        raise BadRequestException("não encontrei nenhum SKILL.md nesse endereço")
    names = {f: f.rsplit("/", 1)[-1] or src.repo for f in folders}
    if len(folders) > 1 and not pick:
        return Found(choices=sorted(names.values()))
    chosen = folders if pick == "all" else [f for f in folders if not pick or names[f] == pick]
    if not chosen:
        raise BadRequestException(f"não há nenhum procedimento chamado {pick} nesse repositório")
    raw = f"https://raw.githubusercontent.com/{src.owner}/{src.repo}/{urllib.parse.quote(ref)}/"
    found = Found()
    for folder in chosen[:MAX_FILES]:
        prefix = f"{folder}/" if folder else ""
        skill_md = next(
            p
            for p in inside
            if SKILL_MD.search(p) and p.startswith(prefix) and "/" not in p[len(prefix) :]
        )
        text = await _get(raw + urllib.parse.quote(skill_md))
        if len(text) > MAX_SKILL_MD:
            raise BadRequestException(f"o SKILL.md de {names[folder]} é grande demais")
        name, description, body = parse_skill_md(text, names[folder])
        if len(description) < 8:
            raise BadRequestException(f"{names[folder]} não diz quando se usa (description)")
        files: dict[str, str] = {}
        total = len(text)
        others = [p for p in inside if p.startswith(prefix) and p != skill_md and TEXT.search(p)]
        for path in others[: MAX_FILES - 1]:
            content = await _get(raw + urllib.parse.quote(path))
            total += len(content)
            if total > MAX_BYTES:
                break
            if "\x00" not in content:
                files[path[len(prefix) :]] = content
        where = f"github.com/{src.owner}/{src.repo}" + (f"/{folder}" if folder else "")
        found.skills.append(Fetched(name, description, body, files, where))
    return found
