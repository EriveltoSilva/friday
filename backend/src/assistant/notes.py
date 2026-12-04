"""Read-only access to the configured folders of markdown notes."""

from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import PlainTextResponse

from assistant.config import Settings, get_settings
from assistant.paths import safe_join

router = APIRouter(tags=["notes"])

EXCLUDED = {"CLAUDE.md"}  # agent config files, not notes


def _is_note(path: Path) -> bool:
    return path.suffix == ".md" and path.name not in EXCLUDED


def notes_tree(folder: Path, root: Path, folder_index: int) -> dict:
    """{"name", "notes": [{"title", "file"}], "dirs": [...]}, empty dirs pruned.

    `file` is "<folder_index>/<path relative to the folder>", which is what
    GET /note expects back.
    """
    tree: dict = {"name": folder.name, "notes": [], "dirs": []}
    for entry in sorted(folder.iterdir()):
        if entry.name.startswith("."):
            continue
        if entry.is_dir():
            sub = notes_tree(entry, root, folder_index)
            if sub["notes"] or sub["dirs"]:
                tree["dirs"].append(sub)
        elif _is_note(entry):
            relative = entry.relative_to(root).as_posix()
            tree["notes"].append({"title": entry.stem, "file": f"{folder_index}/{relative}"})
    return tree


def _notes_root(settings: Settings, index: int) -> Path:
    if not 0 <= index < len(settings.notes):
        raise HTTPException(404, "No such notes folder")
    root = settings.notes[index].path.expanduser().resolve()
    if not root.is_dir():
        raise HTTPException(404, "Notes folder does not exist")
    return root


@router.get("/tree")
def get_tree(orb: int, settings: Annotated[Settings, Depends(get_settings)]) -> dict:
    root = _notes_root(settings, orb)
    tree = notes_tree(root, root, orb)
    tree["name"] = settings.notes[orb].title
    return tree


@router.get("/note", response_class=PlainTextResponse)
def get_note(f: str, settings: Annotated[Settings, Depends(get_settings)]) -> str:
    """f = "<folder_index>/<relative path>", as produced by /tree."""
    index, _, relative = f.partition("/")
    if not index.isdigit():
        raise HTTPException(404, "Note not found")
    target = safe_join(_notes_root(settings, int(index)), relative)
    if target is None or not _is_note(target) or not target.is_file():
        raise HTTPException(404, "Note not found")
    return target.read_text(encoding="utf-8", errors="replace")
