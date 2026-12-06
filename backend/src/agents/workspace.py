"""Each user's files on this server: the agent's working folder.

    <workspace_dir>/<user id>/<area>/...
        area: chats/<id> (a conversation), projects/<id> (all of a project's
        conversations), agents/<id> (a background agent's folder)

Paths given by the model are relative to the area and never leave it (safe_join);
a user's whole workspace has a quota (settings.workspace_quota_mb).
"""

import io
import re
import shutil
import uuid
import zipfile
from pathlib import Path

from src.core.config import Settings
from src.core.filesystem import safe_join

MAX_READ_CHARS = 100_000
MAX_LIST = 300
MAX_HITS = 50
TEXT = {
    ".txt", ".md", ".markdown", ".csv", ".tsv", ".json", ".yaml", ".yml", ".html", ".htm",
    ".css", ".js", ".mjs", ".ts", ".tsx", ".jsx", ".py", ".sql", ".sh", ".xml", ".svg",
    ".toml", ".ini", ".log", ".rst",
}  # fmt: skip


class WorkspaceError(Exception):
    """A path outside the area, a missing file, the quota... (said to the model)."""


def user_root(settings: Settings, user_id: uuid.UUID) -> Path:
    return settings.workspace_dir.resolve() / str(user_id)


def area_dir(settings: Settings, user_id: uuid.UUID, area: str) -> Path:
    root = user_root(settings, user_id)
    folder = safe_join(root, area) if area else None
    if folder is None:
        raise WorkspaceError("área de trabalho inválida")
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def _inside(folder: Path, path: str) -> Path:
    target = safe_join(folder, (path or "").strip().lstrip("/"))
    if target is None:
        raise WorkspaceError("esse caminho sai da pasta de trabalho")
    return target


def _rel(folder: Path, p: Path) -> str:
    return p.relative_to(folder).as_posix()


def is_text(p: Path) -> bool:
    return p.suffix.lower() in TEXT or not p.suffix


def used_bytes(settings: Settings, user_id: uuid.UUID) -> int:
    root = user_root(settings, user_id)
    if not root.exists():
        return 0
    return sum(f.stat().st_size for f in root.rglob("*") if f.is_file())


def list_files(folder: Path, sub: str = "") -> list[dict]:
    base = _inside(folder, sub)
    if not base.exists():
        return []
    out = []
    for p in sorted(base.rglob("*")):
        if any(part.startswith(".") for part in p.relative_to(folder).parts):
            continue
        if p.is_file():
            out.append({"path": _rel(folder, p), "bytes": p.stat().st_size})
        if len(out) >= MAX_LIST:
            break
    return out


def read_file(folder: Path, path: str) -> dict:
    p = _inside(folder, path)
    if not p.is_file():
        raise WorkspaceError(f"não existe o ficheiro {path}")
    if not is_text(p):
        return {"path": path, "bytes": p.stat().st_size, "binary": True}
    text = p.read_text(encoding="utf-8", errors="replace")
    cut = len(text) > MAX_READ_CHARS
    return {"path": path, "text": text[:MAX_READ_CHARS], "truncated": cut}


def search_files(folder: Path, query: str) -> list[dict]:
    q = (query or "").strip().lower()
    if not q:
        raise WorkspaceError("diz o que procurar")
    hits = []
    for f in list_files(folder):
        p = folder / f["path"]
        if q in f["path"].lower():
            hits.append({"path": f["path"], "line": 0, "text": "(no nome)"})
        if not is_text(p):
            continue
        for n, line in enumerate(p.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            if q in line.lower():
                hits.append({"path": f["path"], "line": n, "text": line.strip()[:200]})
                if len(hits) >= MAX_HITS:
                    return hits
    return hits


def write_file(
    settings: Settings,
    user_id: uuid.UUID,
    folder: Path,
    path: str,
    content: str,
    append: bool = False,
) -> dict:
    """Create or replace a file; with `append`, add to its end (a big file in parts)."""
    p = _inside(folder, path)
    if p == folder or p.is_dir():
        raise WorkspaceError("diz o nome do ficheiro")
    data = content.encode()
    old = p.stat().st_size if p.is_file() else 0
    grows = len(data) if append else len(data) - old
    if used_bytes(settings, user_id) + grows > settings.workspace_quota_mb * 1_000_000:
        raise WorkspaceError("a pasta de trabalho está cheia: apaga ficheiros antigos")
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("ab" if append else "wb") as f:
        f.write(data)
    return {"path": _rel(folder, p), "bytes": p.stat().st_size}


def save_bytes(folder: Path, path: str, data: bytes) -> str:
    """A file the BAIO made itself (a screenshot...): no quota check."""
    p = _inside(folder, path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)
    return _rel(folder, p)


def file_path(folder: Path, path: str) -> Path:
    """A file to serve (preview, download)."""
    p = _inside(folder, path)
    if not p.is_file():
        raise WorkspaceError(f"não existe o ficheiro {path}")
    return p


AREA = re.compile(r"^(chats|projects|agents)/[0-9a-f-]{36}$")
MAX_SCAN = 5_000  # files looked at when searching a user's whole workspace


def _words(text: str) -> list[str]:
    return [w for w in re.split(r"[^\w]+", text.lower().replace("_", " ")) if w]


def find(settings: Settings, user_id: uuid.UUID, query: str, limit: int = 5) -> list[dict]:
    """A user's files in every area (conversations, projects, agents) whose path matches
    `query` ("data engineering", "relatorio.html", "site/index.html"): the best first,
    and the newest among equals. [{area, path, name, bytes, modified}]"""
    root = user_root(settings, user_id)
    wanted, exact = _words(query), query.strip().lower().lstrip("/")
    if not wanted or not root.is_dir():
        return []
    scored = []
    for i, p in enumerate(root.glob("*/*/**/*")):
        if i >= MAX_SCAN:
            break
        rel = p.relative_to(root).parts
        area, path = "/".join(rel[:2]), "/".join(rel[2:])
        if not p.is_file() or not AREA.match(area) or any(x.startswith(".") for x in rel):
            continue
        name = p.name.lower()
        words = _words(path)
        if path.lower() == exact or name == exact:
            score = 3
        elif all(any(w in x for x in words) for w in wanted):
            score = 2 if all(w in name for w in wanted) else 1
        else:
            continue
        stat = p.stat()
        scored.append((score, stat.st_mtime, area, path, p.name, stat.st_size))
    scored.sort(key=lambda t: (t[0], t[1]), reverse=True)
    return [
        {"area": a, "path": path, "name": n, "bytes": b, "modified": m}
        for _, m, a, path, n, b in scored[:limit]
    ]


def zip_folder(folder: Path) -> bytes:
    """The whole folder as a ZIP (a project to download)."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        for f in list_files(folder):
            z.write(folder / f["path"], f["path"])
    return buf.getvalue()


def remove_area(settings: Settings, user_id: uuid.UUID, area: str) -> None:
    folder = safe_join(user_root(settings, user_id), area)
    if folder and folder.exists():
        shutil.rmtree(folder, ignore_errors=True)
