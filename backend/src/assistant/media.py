"""The media "airlock": the only folder images and 3D models come from."""

from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse

from assistant.config import Settings, get_settings
from assistant.paths import safe_join

router = APIRouter(tags=["media"])

EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".gif", ".webm", ".glb", ".gltf"}


def is_media(path: Path) -> bool:
    return path.is_file() and path.suffix.lower() in EXTENSIONS


def media_tree(folder: Path, root: Path) -> dict:
    """{"name", "items": ["sub/file.png"], "dirs": [...]}.

    Empty folders are hidden unless they hold a README (made on purpose, so
    users can discover where to drop files).
    """
    tree: dict = {"name": folder.name, "items": [], "dirs": []}
    for entry in sorted(folder.iterdir()):
        if entry.name.startswith("."):
            continue
        if entry.is_dir():
            sub = media_tree(entry, root)
            if sub["items"] or sub["dirs"] or (entry / "README.md").is_file():
                tree["dirs"].append(sub)
        elif is_media(entry):
            tree["items"].append(entry.relative_to(root).as_posix())
    return tree


def find_media(media_dir: Path, src: str) -> str | None:
    """Turn a reference like "misc/a.png" or "/media/misc/a.png" into the
    file's path relative to media_dir, or None if it is not in the airlock.

    If the exact path misses but exactly one file has that name, use it
    (forgives an AI guessing the wrong subfolder).
    """
    root = media_dir.expanduser().resolve()
    relative = src.strip().lstrip("/").removeprefix("media/")
    target = safe_join(root, relative)
    if target is not None and is_media(target):
        return target.relative_to(root).as_posix()

    name = Path(relative).name.lower()
    matches = [p for p in root.rglob("*") if is_media(p) and p.name.lower() == name]
    if name and len(matches) == 1:
        return matches[0].relative_to(root).as_posix()
    return None


@router.get("/props")
def get_props(settings: Annotated[Settings, Depends(get_settings)]) -> dict:
    root = settings.media_dir.expanduser().resolve()
    if not root.is_dir():
        return {"name": "Props", "items": [], "dirs": []}
    tree = media_tree(root, root)
    tree["name"] = "Props"
    return tree


@router.get("/media/{path:path}")
def get_media(path: str, settings: Annotated[Settings, Depends(get_settings)]) -> FileResponse:
    target = safe_join(settings.media_dir, path)
    if target is None or not is_media(target):
        raise HTTPException(404, "Not found")
    return FileResponse(target)
