"""Read-only access to the configured folders of markdown notes."""

from pathlib import Path

from src.core.config import Settings
from src.core.exceptions import NotFoundException
from src.core.filesystem import safe_join
from src.stage.schemas import NotesTreeResponse, NoteSummary

EXCLUDED = {"CLAUDE.md"}  # agent config files, not notes


def _is_note(path: Path) -> bool:
    return path.suffix == ".md" and path.name not in EXCLUDED


def _tree(folder: Path, root: Path, folder_index: int) -> NotesTreeResponse:
    """The folder's notes and subfolders, empty ones pruned."""
    tree = NotesTreeResponse(name=folder.name)
    for entry in sorted(folder.iterdir()):
        if entry.name.startswith("."):
            continue
        if entry.is_dir():
            sub = _tree(entry, root, folder_index)
            if sub.notes or sub.dirs:
                tree.dirs.append(sub)
        elif _is_note(entry):
            relative = entry.relative_to(root).as_posix()
            tree.notes.append(NoteSummary(title=entry.stem, file=f"{folder_index}/{relative}"))
    return tree


def _root(settings: Settings, index: int) -> Path:
    if not 0 <= index < len(settings.notes):
        raise NotFoundException("No such notes folder")
    root = settings.notes[index].path.expanduser().resolve()
    if not root.is_dir():
        raise NotFoundException("Notes folder does not exist")
    return root


def notes_tree(settings: Settings, index: int) -> NotesTreeResponse:
    root = _root(settings, index)
    tree = _tree(root, root, index)
    tree.name = settings.notes[index].title
    return tree


def read_note(settings: Settings, file: str) -> str:
    """file = "<folder index>/<relative path>", as given by notes_tree."""
    index, _, relative = file.partition("/")
    if not index.isdigit():
        raise NotFoundException("Note not found")
    target = safe_join(_root(settings, int(index)), relative)
    if target is None or not _is_note(target) or not target.is_file():
        raise NotFoundException("Note not found")
    return target.read_text(encoding="utf-8", errors="replace")
