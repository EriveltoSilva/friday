"""The stage (the desktop app's hand-tracked screen) and this computer.

GET  /config                 the ring's orbs
GET  /presence               idle | listening | thinking | speaking, mood, voice wave
GET  /tree?orb=i · /note?f=  folders of markdown notes
GET  /props · /media/{path}  the media airlock: images and 3D models
POST /cmd                    put something on the board; POST/GET /state the stage's heartbeat
GET  /fs/places|list|stat|text|raw · POST /fs/open   the file explorer
GET/POST /desktop            the real mouse and keyboard (Windows / WSL)

All of it reads this machine, so the backend listens on 127.0.0.1 only. The board's
state, the files and the mouse/keyboard also need a session (the desktop app's login). When the
PC becomes a paired node (Docs/PRD.md), this moves to the desktop app.
"""

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import FileResponse, PlainTextResponse

from src.core.config import SettingsDep
from src.core.security import get_current_user
from src.stage.schemas import (
    BoardCommand,
    DesktopEventsRequest,
    DesktopStatusResponse,
    FileEntry,
    FolderListing,
    MediaTreeResponse,
    NotesTreeResponse,
    OpenFileRequest,
    PlaceSummary,
    PresenceResponse,
    StageConfigResponse,
)
from src.stage.services import (
    board_services,
    desktop_services,
    files_services,
    media_services,
    notes_services,
    presence_services,
    stage_services,
)

router = APIRouter(tags=["stage"])
# what reads or drives this PC needs a session (the desktop app logs in)
LOGGED_IN = [Depends(get_current_user)]
files_router = APIRouter(prefix="/fs", tags=["files"], dependencies=LOGGED_IN)
desktop_router = APIRouter(prefix="/desktop", tags=["desktop"], dependencies=LOGGED_IN)

# ---------------------------------------------------------------- the stage


@router.get("/config")
def get_config(settings: SettingsDep) -> StageConfigResponse:
    return stage_services.stage_config(settings)


@router.get("/presence")
def get_presence(settings: SettingsDep) -> PresenceResponse:
    return presence_services.read_presence(settings.state_dir, settings.state_timeout_s)


@router.get("/tree")
def get_notes_tree(orb: int, settings: SettingsDep) -> NotesTreeResponse:
    return notes_services.notes_tree(settings, orb)


@router.get("/note", response_class=PlainTextResponse)
def get_note(f: str, settings: SettingsDep) -> str:
    return notes_services.read_note(settings, f)


@router.get("/props")
def get_props(settings: SettingsDep) -> MediaTreeResponse:
    return media_services.media_tree(settings.media_dir)


@router.get("/media/{path:path}")
def get_media(path: str, settings: SettingsDep) -> FileResponse:
    return FileResponse(media_services.media_file(settings.media_dir, path))


@router.post("/cmd", status_code=204)
def post_command(cmd: BoardCommand, settings: SettingsDep) -> None:
    board_services.queue_command(cmd, settings)


@router.post("/state", dependencies=LOGGED_IN)
async def post_state(request: Request) -> list[dict]:
    return board_services.exchange_scene(await request.body())


@router.get("/state", dependencies=LOGGED_IN)
def get_state() -> Response:
    return Response(
        board_services.scene(),
        media_type="application/json",
        headers={"Cache-Control": "no-store"},
    )


# ---------------------------------------------------------------- files


@files_router.get("/places")
def get_places(settings: SettingsDep) -> list[PlaceSummary]:
    return files_services.places(settings.files_root)


@files_router.get("/list")
def get_list(settings: SettingsDep, path: str = "", hidden: bool = False) -> FolderListing:
    return files_services.list_folder(settings.files_root, path, hidden)


@files_router.get("/stat")
def get_stat(settings: SettingsDep, path: str) -> FileEntry:
    return files_services.stat_path(settings.files_root, path)


@files_router.get("/text", response_class=PlainTextResponse)
def get_text(settings: SettingsDep, path: str) -> PlainTextResponse:
    text = files_services.read_text(settings.files_root, path)
    return PlainTextResponse(text.text, headers={"X-Truncated": "1" if text.truncated else "0"})


@files_router.get("/raw")
def get_raw(settings: SettingsDep, path: str) -> FileResponse:
    # inline, with Range support (video seeking)
    return FileResponse(files_services.raw_file(settings.files_root, path))


@files_router.post("/open", status_code=204)
def post_open(body: OpenFileRequest, settings: SettingsDep) -> None:
    files_services.open_path(settings.files_root, body.path)


# ---------------------------------------------------------------- desktop control


@desktop_router.get("")
def get_desktop_status(settings: SettingsDep) -> DesktopStatusResponse:
    return desktop_services.status(settings)


@desktop_router.post("", status_code=204)
def post_desktop_events(body: DesktopEventsRequest, settings: SettingsDep) -> None:
    desktop_services.run_events(settings, body)
