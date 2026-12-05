"""Paths on this computer, kept inside the folders the settings allow.

safe_join(root, relative)   a path inside root, or None (notes, media)
resolve(root, raw)          an existing path under root; accepts ~ and C:\\... (WSL)
find_places(root)           the quick-access folders (home, Documents, Windows drives...)
"""

import getpass
import re
from pathlib import Path

from src.core.exceptions import NotFoundException, UnauthorizedException


def safe_join(root: Path, relative: str) -> Path | None:
    """Resolve `relative` inside `root`, or None if it escapes the root.

    Resolves symlinks and `..` first, then checks containment. A string
    prefix check is not enough (`/data/media-evil` starts with `/data/media`).
    """
    root = root.expanduser().resolve()
    target = (root / relative.lstrip("/")).resolve()
    if target == root or root in target.parents:
        return target
    return None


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
        raise UnauthorizedException("fora da pasta permitida")
    if not path.exists():
        raise NotFoundException("não existe")
    return path


def find_places(root: Path) -> list[tuple[str, str]]:
    """(title, path) of the usual folders that exist and live under `root`."""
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
            places.append((title, str(real)))
    return places
