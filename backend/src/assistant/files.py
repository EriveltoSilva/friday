"""Browse, read and open any file on the computer (everything under `files_root`).

GET  /fs/places           quick-access folders (home, Documents, Windows, drives...)
GET  /fs/list?path=...    a folder's entries, folders first
GET  /fs/stat?path=...    one entry
GET  /fs/text?path=...    a text file's content (415 if it is binary)
GET  /fs/raw?path=...     the file's bytes (images, video, audio, pdf, 3D models)
POST /fs/open {"path"}    open it with the computer's own default app

Paths are absolute. `~` and Windows paths (C:\\Users\\...) are accepted too.
"""

import getpass
import os
import platform
import re
import shutil
import stat
import subprocess
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response
from fastapi.responses import FileResponse, PlainTextResponse
from pydantic import BaseModel

from assistant.config import Settings, get_settings

router = APIRouter(prefix="/fs", tags=["files"])

MAX_ENTRIES = 5000  # a folder bigger than this is cut (huge node_modules, /proc...)
TEXT_LIMIT = 1_000_000  # bytes of a text file sent to the screen

KINDS = {
    "image": "png jpg jpeg webp gif bmp svg ico avif",
    "video": "mp4 webm mov mkv m4v ogv",
    "audio": "mp3 wav ogg m4a flac aac opus",
    "pdf": "pdf",
    "model": "glb gltf",
    "markdown": "md markdown",
    "text": (
        "txt log csv tsv json jsonl yaml yml toml ini cfg conf env xml html htm css scss "
        "js jsx ts tsx mjs cjs py pyi ipynb rb go rs java kt c h cpp hpp cs php sh bash zsh "
        "ps1 bat cmd sql graphql vue svelte lua r swift dart tex rst gitignore lock"
    ),
    "archive": "zip tar gz tgz bz2 xz 7z rar",
}
EXT_KIND = {ext: kind for kind, exts in KINDS.items() for ext in exts.split()}
TEXT_NAMES = {"makefile", "dockerfile", "license", "readme", "procfile", "gemfile"}


class Entry(BaseModel):
    name: str
    path: str
    dir: bool
    kind: str  # dir | image | video | audio | pdf | model | markdown | text | archive | other
    size: int | None = None
    mtime: float | None = None


class Listing(BaseModel):
    path: str
    name: str
    parent: str | None
    entries: list[Entry]
    hidden: int  # how many dot-files were left out
    truncated: bool


class Place(BaseModel):
    title: str
    path: str


class OpenRequest(BaseModel):
    path: str


Config = Annotated[Settings, Depends(get_settings)]


def kind_of(path: Path) -> str:
    ext = path.suffix.lower().lstrip(".")
    if ext in EXT_KIND:
        return EXT_KIND[ext]
    name = path.name.lower()
    if name in TEXT_NAMES or (name.startswith(".") and not ext):  # .bashrc, .env...
        return "text"
    return "other"


def resolve(root: Path, raw: str) -> Path:
    """The real path `raw` points to: must exist and live under `root`."""
    root = root.expanduser().resolve()
    windows = re.match(r"^([A-Za-z]):[\\/]?(.*)$", raw)
    if windows:  # C:\Users\me -> /mnt/c/Users/me (WSL)
        drive, rest = windows.groups()
        raw = f"/mnt/{drive.lower()}/{rest.replace(chr(92), '/')}"
    path = Path(raw).expanduser() if raw else root
    path = (path if path.is_absolute() else root / path).resolve()
    if path != root and root not in path.parents:
        raise HTTPException(403, "fora da pasta permitida")
    if not path.exists():
        raise HTTPException(404, "não existe")
    return path


def to_entry(path: Path, info: os.stat_result | None = None) -> Entry:
    try:
        info = info or path.stat()
    except OSError:  # a broken link, or no permission to look
        return Entry(name=path.name, path=str(path), dir=False, kind="other")
    is_dir = stat.S_ISDIR(info.st_mode)
    return Entry(
        name=path.name or str(path),
        path=str(path),
        dir=is_dir,
        kind="dir" if is_dir else kind_of(path),
        size=None if is_dir else info.st_size,
        mtime=info.st_mtime,
    )


def list_dir(folder: Path, show_hidden: bool) -> Listing:
    entries: list[Entry] = []
    hidden = 0
    truncated = False
    with os.scandir(folder) as it:
        for d in it:
            if d.name.startswith(".") and not show_hidden:
                hidden += 1
                continue
            if len(entries) >= MAX_ENTRIES:
                truncated = True
                break
            try:
                info = d.stat()
            except OSError:
                info = None
            entries.append(to_entry(Path(d.path), info))
    entries.sort(key=lambda e: (not e.dir, e.name.casefold()))
    return Listing(
        path=str(folder),
        name=folder.name or str(folder),
        parent=str(folder.parent) if folder.parent != folder else None,
        entries=entries,
        hidden=hidden,
        truncated=truncated,
    )


def find_places(root: Path) -> list[Place]:
    home = Path.home()
    found = [("Início", home)]
    for sub, title in [
        ("Desktop", "Ambiente de trabalho"),
        ("Documents", "Documentos"),
        ("Downloads", "Transferências"),
        ("Pictures", "Imagens"),
        ("Videos", "Vídeos"),
    ]:
        found.append((title, home / sub))
    # WSL: the Windows side of the same person, and the Windows drives
    windows_home = Path("/mnt/c/Users") / getpass.getuser()
    found.append(("Windows", windows_home))
    found.append(("Win · Transferências", windows_home / "Downloads"))
    mnt = Path("/mnt")
    try:
        drives = sorted(d for d in mnt.iterdir() if len(d.name) == 1)
    except OSError:
        drives = []
    found += [(f"{d.name.upper()}:", d) for d in drives]
    found.append(("Raiz /", Path("/")))

    root = root.expanduser().resolve()
    places = []
    for title, path in found:
        try:
            ok = path.is_dir()
            real = path.resolve()
        except OSError:
            continue
        if ok and (real == root or root in real.parents):
            places.append(Place(title=title, path=str(real)))
    return places


def open_with_system(path: Path) -> None:
    if platform.system() == "Darwin":
        cmd = ["open", str(path)]
    elif "microsoft" in platform.release().lower():  # WSL: Windows opens it
        if shutil.which("wslview"):
            cmd = ["wslview", str(path)]
        else:
            win = subprocess.run(
                ["wslpath", "-w", str(path)], capture_output=True, text=True, check=True
            ).stdout.strip()
            cmd = ["explorer.exe", win]
    else:
        cmd = ["xdg-open", str(path)]
    subprocess.Popen(
        cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True
    )


# ---------------------------------------------------------------- routes


@router.get("/places")
def get_places(settings: Config) -> list[Place]:
    return find_places(settings.files_root)


@router.get("/list")
def get_list(settings: Config, path: str = "", hidden: bool = False) -> Listing:
    folder = resolve(settings.files_root, path or str(Path.home()))
    if not folder.is_dir():
        raise HTTPException(400, "não é uma pasta")
    try:
        return list_dir(folder, hidden)
    except PermissionError as e:
        raise HTTPException(403, "sem permissão") from e


@router.get("/stat")
def get_stat(settings: Config, path: str) -> Entry:
    return to_entry(resolve(settings.files_root, path))


@router.get("/text", response_class=PlainTextResponse)
def get_text(settings: Config, path: str) -> Response:
    file = resolve(settings.files_root, path)
    if file.is_dir():
        raise HTTPException(400, "é uma pasta")
    try:
        with file.open("rb") as f:
            data = f.read(TEXT_LIMIT + 1)
    except PermissionError as e:
        raise HTTPException(403, "sem permissão") from e
    if b"\0" in data[:8192]:
        raise HTTPException(415, "ficheiro binário")
    truncated = len(data) > TEXT_LIMIT
    return PlainTextResponse(
        data[:TEXT_LIMIT].decode("utf-8", "replace"),
        headers={"X-Truncated": "1" if truncated else "0"},
    )


@router.get("/raw")
def get_raw(settings: Config, path: str) -> FileResponse:
    file = resolve(settings.files_root, path)
    if not file.is_file():
        raise HTTPException(400, "não é um ficheiro")
    if not os.access(file, os.R_OK):
        raise HTTPException(403, "sem permissão")
    return FileResponse(file)  # inline, with Range support (video seeking)


@router.post("/open", status_code=204)
def post_open(body: OpenRequest, settings: Config) -> None:
    target = resolve(settings.files_root, body.path)
    try:
        open_with_system(target)
    except (OSError, subprocess.CalledProcessError) as e:
        raise HTTPException(501, f"não consegui abrir: {e}") from e
