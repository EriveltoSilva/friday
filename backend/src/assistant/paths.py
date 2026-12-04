from pathlib import Path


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
