"""Browse, read and open any file on the computer (everything under `files_root`).

Paths are absolute. `~` and Windows paths (C:\\Users\\...) are accepted too.
"""

import os
import platform
import shutil
import stat
import subprocess
from pathlib import Path

from src.core.exceptions import (
    BadRequestException,
    NotConfiguredException,
    UnauthorizedException,
    UnsupportedMediaTypeException,
)
from src.core.filesystem import find_places, resolve
from src.stage.schemas import FileEntry, FileText, FolderListing, PlaceSummary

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


def kind_of(path: Path) -> str:
    ext = path.suffix.lower().lstrip(".")
    if ext in EXT_KIND:
        return EXT_KIND[ext]
    name = path.name.lower()
    if name in TEXT_NAMES or (name.startswith(".") and not ext):  # .bashrc, .env...
        return "text"
    return "other"


def to_entry(path: Path, info: os.stat_result | None = None) -> FileEntry:
    try:
        info = info or path.stat()
    except OSError:  # a broken link, or no permission to look
        return FileEntry(name=path.name, path=str(path), dir=False, kind="other")
    is_dir = stat.S_ISDIR(info.st_mode)
    return FileEntry(
        name=path.name or str(path),
        path=str(path),
        dir=is_dir,
        kind="dir" if is_dir else kind_of(path),
        size=None if is_dir else info.st_size,
        mtime=info.st_mtime,
    )


def places(root: Path) -> list[PlaceSummary]:
    return [PlaceSummary(title=title, path=path) for title, path in find_places(root)]


def list_folder(root: Path, path: str, show_hidden: bool) -> FolderListing:
    folder = resolve(root, path or str(Path.home()))
    if not folder.is_dir():
        raise BadRequestException("não é uma pasta")
    entries: list[FileEntry] = []
    hidden = 0
    truncated = False
    try:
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
    except PermissionError as e:
        raise UnauthorizedException("sem permissão") from e
    entries.sort(key=lambda e: (not e.dir, e.name.casefold()))
    return FolderListing(
        path=str(folder),
        name=folder.name or str(folder),
        parent=str(folder.parent) if folder.parent != folder else None,
        entries=entries,
        hidden=hidden,
        truncated=truncated,
    )


def stat_path(root: Path, path: str) -> FileEntry:
    return to_entry(resolve(root, path))


def read_text(root: Path, path: str) -> FileText:
    file = resolve(root, path)
    if file.is_dir():
        raise BadRequestException("é uma pasta")
    try:
        with file.open("rb") as f:
            data = f.read(TEXT_LIMIT + 1)
    except PermissionError as e:
        raise UnauthorizedException("sem permissão") from e
    if b"\0" in data[:8192]:
        raise UnsupportedMediaTypeException("ficheiro binário")
    return FileText(
        text=data[:TEXT_LIMIT].decode("utf-8", "replace"), truncated=len(data) > TEXT_LIMIT
    )


def raw_file(root: Path, path: str) -> Path:
    file = resolve(root, path)
    if not file.is_file():
        raise BadRequestException("não é um ficheiro")
    if not os.access(file, os.R_OK):
        raise UnauthorizedException("sem permissão")
    return file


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


def open_path(root: Path, path: str) -> None:
    target = resolve(root, path)
    try:
        open_with_system(target)
    except (OSError, subprocess.CalledProcessError) as e:
        raise NotConfiguredException(f"não consegui abrir: {e}") from e
