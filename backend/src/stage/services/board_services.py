"""The board: how the assistant (or any script) puts things on the screen.

  agent --POST /cmd-->  queue  --response of POST /state-->  the stage
  agent <--GET /state--  last scene  <--POST /state--  the stage

The stage POSTs its scene ~45 times a second and receives the queued commands
in the response. The scene is stored as-is so agents can look at the board
before acting (GET /state). Kept in memory: one stage per backend.
"""

from collections import deque

from src.core.config import Settings
from src.core.exceptions import BadRequestException
from src.core.filesystem import resolve
from src.stage.schemas import BoardCommand
from src.stage.services.media_services import find_media

MEDIA_ACTIONS = {"add_img", "hand", "give", "present"}
COMMANDS_PER_POLL = 8
MAX_QUEUE = 256
MAX_SCENE_BYTES = 256 * 1024

commands: deque[dict] = deque(maxlen=MAX_QUEUE)
_scene: bytes = b"{}"


def queue_command(cmd: BoardCommand, settings: Settings) -> None:
    if cmd.a in MEDIA_ACTIONS and cmd.src:
        relative = find_media(settings.media_dir, cmd.src)
        if relative is None:
            raise BadRequestException(f"{cmd.src!r} is not in the media folder")
        cmd.src = f"/media/{relative}"
    if cmd.a == "open":
        if not cmd.path:
            raise BadRequestException("open needs a path")
        cmd.path = str(resolve(settings.files_root, cmd.path))
    commands.append(cmd.model_dump(exclude_none=True))


def exchange_scene(body: bytes) -> list[dict]:
    """Keep the stage's scene; hand it the next queued commands."""
    global _scene
    _scene = body if 0 < len(body) <= MAX_SCENE_BYTES else b"{}"
    return [commands.popleft() for _ in range(min(COMMANDS_PER_POLL, len(commands)))]


def scene() -> bytes:
    return _scene
