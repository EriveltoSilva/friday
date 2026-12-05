from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

# ---------------------------------------------------------------- the stage


class OrbSummary(BaseModel):
    title: str
    kind: Literal["notes", "media", "files", "voice", "desktop"]


class StageConfigResponse(BaseModel):
    name: str
    orbs: list[OrbSummary]


class PresenceResponse(BaseModel):
    state: Literal["idle", "listening", "thinking", "speaking"] = "idle"
    mood: str = "green"
    wave: list[float] | None = None


# ---------------------------------------------------------------- notes and media


class NoteSummary(BaseModel):
    title: str
    file: str  # "<folder index>/<path in the folder>": what GET /note expects back


class NotesTreeResponse(BaseModel):
    name: str
    notes: list[NoteSummary] = []
    dirs: list["NotesTreeResponse"] = []


class MediaTreeResponse(BaseModel):
    name: str
    items: list[str] = []  # paths relative to the media folder
    dirs: list["MediaTreeResponse"] = []


# ---------------------------------------------------------------- the board

# The allowlist: the only things anyone may ask the board to do.
BoardAction = Literal[
    "add_img", "add_card", "clear", "reset", "hand", "give", "yank",
    "hover", "scroll_note", "widget", "explode", "assemble", "present", "open",
]  # fmt: skip


class BoardCommand(BaseModel):
    # Action-specific fields (title, body, x, y, file...) pass through as-is.
    model_config = ConfigDict(extra="allow")

    a: BoardAction
    src: str | None = None
    path: str | None = None  # "open": a folder or file anywhere on the computer


# ---------------------------------------------------------------- files


class FileEntry(BaseModel):
    name: str
    path: str
    dir: bool
    kind: str  # dir | image | video | audio | pdf | model | markdown | text | archive | other
    size: int | None = None
    mtime: float | None = None


class FolderListing(BaseModel):
    path: str
    name: str
    parent: str | None
    entries: list[FileEntry]
    hidden: int  # how many dot-files were left out
    truncated: bool


class PlaceSummary(BaseModel):
    title: str
    path: str


class OpenFileRequest(BaseModel):
    path: str


class FileText(BaseModel):
    text: str
    truncated: bool


# ---------------------------------------------------------------- desktop control


class MoveEvent(BaseModel):
    t: Literal["move"]
    x: float = Field(ge=0, le=1)
    y: float = Field(ge=0, le=1)


class ButtonEvent(BaseModel):
    t: Literal["down", "up", "click"]
    b: Literal["left", "right"] = "left"


class WheelEvent(BaseModel):
    t: Literal["wheel"]
    dy: int = Field(ge=-2400, le=2400)


class KeysEvent(BaseModel):
    t: Literal["keys"]
    keys: str = Field(max_length=60)


class TypeEvent(BaseModel):
    t: Literal["type"]
    text: str = Field(max_length=4000)


DesktopEvent = Annotated[
    MoveEvent | ButtonEvent | WheelEvent | KeysEvent | TypeEvent, Field(discriminator="t")
]


class DesktopEventsRequest(BaseModel):
    events: list[DesktopEvent] = Field(max_length=64)


class DesktopStatusResponse(BaseModel):
    available: bool
    reason: str = ""
    ready: bool = False
    screen: tuple[int, int] | None = None
