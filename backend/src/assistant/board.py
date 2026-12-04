"""The board: how the assistant (or any script) puts things on the screen.

  agent --POST /cmd-->  queue  --response of POST /state-->  stage.html
  agent <--GET /state--  last scene  <--POST /state--  stage.html

stage.html POSTs its scene ~45 times a second and receives the queued
commands in the response. The scene is stored as-is so agents can look at
the board before acting (GET /state).
"""

from collections import deque
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, ConfigDict

from assistant.config import Settings, get_settings
from assistant.files import resolve
from assistant.media import find_media

router = APIRouter(tags=["board"])

# The allowlist: the only things anyone may ask the board to do.
Action = Literal[
    "add_img", "add_card", "clear", "reset", "hand", "give", "yank",
    "hover", "scroll_note", "widget", "explode", "assemble", "present", "open",
]  # fmt: skip
MEDIA_ACTIONS = {"add_img", "hand", "give", "present"}

COMMANDS_PER_POLL = 8
MAX_QUEUE = 256
MAX_SCENE_BYTES = 256 * 1024

commands: deque[dict] = deque(maxlen=MAX_QUEUE)
scene: bytes = b"{}"


class Command(BaseModel):
    # Action-specific fields (title, body, x, y, file...) pass through as-is.
    model_config = ConfigDict(extra="allow")

    a: Action
    src: str | None = None
    path: str | None = None  # "open": a folder or file anywhere on the computer


@router.post("/cmd", status_code=204)
def post_command(cmd: Command, settings: Annotated[Settings, Depends(get_settings)]) -> None:
    if cmd.a in MEDIA_ACTIONS and cmd.src:
        relative = find_media(settings.media_dir, cmd.src)
        if relative is None:
            raise HTTPException(400, f"{cmd.src!r} is not in the media folder")
        cmd.src = f"/media/{relative}"
    if cmd.a == "open":
        if not cmd.path:
            raise HTTPException(400, "open needs a path")
        cmd.path = str(resolve(settings.files_root, cmd.path))
    commands.append(cmd.model_dump(exclude_none=True))


@router.post("/state")
async def post_state(request: Request) -> list[dict]:
    global scene
    body = await request.body()
    scene = body if 0 < len(body) <= MAX_SCENE_BYTES else b"{}"
    return [commands.popleft() for _ in range(min(COMMANDS_PER_POLL, len(commands)))]


@router.get("/state")
def get_state() -> Response:
    return Response(scene, media_type="application/json", headers={"Cache-Control": "no-store"})
