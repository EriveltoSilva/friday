"""Control the real Windows mouse and keyboard (from WSL or Windows).

GET  /desktop          is control available? screen size once ready
POST /desktop          {"events": [...]} run in order, e.g.
                         {"t": "move", "x": 0.5, "y": 0.3}     0..1 of the screen
                         {"t": "down" | "up" | "click", "b": "left" | "right"}
                         {"t": "wheel", "dy": -240}            120 = one notch up
                         {"t": "keys", "keys": "ctrl+c"}       any combo
                         {"t": "type", "text": "olá"}          types the text

The work is done by desktop_helper.cs, which powershell.exe compiles once
and keeps running; we write one line per command to its stdin, so a
mouse move costs a pipe write, not a process start.
"""

import atexit
import base64
import platform
import shutil
import subprocess
import threading
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from assistant.config import Settings, get_settings

router = APIRouter(prefix="/desktop", tags=["desktop"])

HELPER_CS = Path(__file__).with_name("desktop_helper.cs")

# key name -> Windows virtual-key code
VK = {
    "ctrl": 0x11, "control": 0x11, "alt": 0x12, "shift": 0x10, "win": 0x5B,
    "tab": 0x09, "enter": 0x0D, "esc": 0x1B, "escape": 0x1B, "space": 0x20,
    "backspace": 0x08, "delete": 0x2E, "del": 0x2E, "insert": 0x2D,
    "home": 0x24, "end": 0x23, "pageup": 0x21, "pagedown": 0x22,
    "left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28,
    "capslock": 0x14, "printscreen": 0x2C,
    "volumeup": 0xAF, "volumedown": 0xAE, "mute": 0xAD,
    "playpause": 0xB3, "nexttrack": 0xB0, "prevtrack": 0xB1,
    **{chr(c): c - 32 for c in range(ord("a"), ord("z") + 1)},
    **{str(d): 0x30 + d for d in range(10)},
    **{f"f{n}": 0x6F + n for n in range(1, 25)},
}  # fmt: skip
# keys that need the "extended" flag, or Windows reads them as the numpad
EXTENDED = {0x2E, 0x2D, 0x24, 0x23, 0x21, 0x22, 0x25, 0x26, 0x27, 0x28, 0x5B}


class Move(BaseModel):
    t: Literal["move"]
    x: float = Field(ge=0, le=1)
    y: float = Field(ge=0, le=1)


class Button(BaseModel):
    t: Literal["down", "up", "click"]
    b: Literal["left", "right"] = "left"


class Wheel(BaseModel):
    t: Literal["wheel"]
    dy: int = Field(ge=-2400, le=2400)


class Keys(BaseModel):
    t: Literal["keys"]
    keys: str = Field(max_length=60)


class Type(BaseModel):
    t: Literal["type"]
    text: str = Field(max_length=4000)


Event = Annotated[Move | Button | Wheel | Keys | Type, Field(discriminator="t")]


class Events(BaseModel):
    events: list[Event] = Field(max_length=64)


class Status(BaseModel):
    available: bool
    reason: str = ""
    ready: bool = False
    screen: tuple[int, int] | None = None


# ---------------------------------------------------------------- the helper process

_lock = threading.Lock()
_proc: subprocess.Popen | None = None
_screen: tuple[int, int] | None = None


def unavailable_reason(settings: Settings) -> str:
    if not settings.desktop_control:
        return "desligado no config (desktop_control: false)"
    if platform.system() == "Windows" or "microsoft" in platform.release().lower():
        return "" if shutil.which("powershell.exe") else "powershell.exe não encontrado"
    return "só funciona no Windows (ou WSL) por agora"


def _start() -> subprocess.Popen:
    script = f"Add-Type -TypeDefinition @'\n{HELPER_CS.read_text()}\n'@\n[DesktopHands]::Run()"
    encoded = base64.b64encode(script.encode("utf-16-le")).decode()
    proc = subprocess.Popen(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-EncodedCommand", encoded],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
        bufsize=1,
    )

    def read_ready() -> None:  # "ready 1920 1080" once the C# compiled
        global _screen
        for line in proc.stdout:
            parts = line.split()
            if len(parts) == 3 and parts[0] == "ready":
                _screen = (int(parts[1]), int(parts[2]))

    threading.Thread(target=read_ready, daemon=True).start()
    return proc


def _send(lines: list[str]) -> None:
    global _proc, _screen
    with _lock:
        for attempt in (1, 2):  # a dead helper is restarted once
            if _proc is None or _proc.poll() is not None:
                _screen = None
                _proc = _start()
            try:
                _proc.stdin.write("".join(line + "\n" for line in lines))
                _proc.stdin.flush()
                return
            except (BrokenPipeError, OSError):
                _proc = None
                if attempt == 2:
                    raise


@atexit.register
def stop() -> None:
    if _proc and _proc.poll() is None:
        _proc.terminate()


def combo_line(keys: str) -> str:
    tokens = []
    for name in keys.lower().replace(" ", "").split("+"):
        vk = VK.get(name)
        if vk is None:
            raise HTTPException(400, f"tecla desconhecida: {name!r}")
        tokens.append(f"{vk}e" if vk in EXTENDED else str(vk))
    return "k " + " ".join(tokens)


def to_lines(event: Move | Button | Wheel | Keys | Type) -> list[str]:
    match event:
        case Move(x=x, y=y):
            return [f"m {x:.5f} {y:.5f}"]
        case Button(t=t, b=b):
            side = "R" if b == "right" else "L"
            return {"down": [f"d {side}"], "up": [f"u {side}"]}.get(t, [f"d {side}", f"u {side}"])
        case Wheel(dy=dy):
            return [f"w {dy}"]
        case Keys(keys=keys):
            return [combo_line(keys)]
        case Type(text=text):
            return [f"t {base64.b64encode(text.encode()).decode()}"] if text else []
    return []


# ---------------------------------------------------------------- routes

Config = Annotated[Settings, Depends(get_settings)]


@router.get("")
def get_status(settings: Config) -> Status:
    reason = unavailable_reason(settings)
    if reason:
        return Status(available=False, reason=reason)
    if _proc is None or _proc.poll() is not None:
        _send([])  # warm up: compiling the helper takes a second or two
    return Status(available=True, ready=_screen is not None, screen=_screen)


@router.post("", status_code=204)
def post_events(body: Events, settings: Config) -> None:
    reason = unavailable_reason(settings)
    if reason:
        raise HTTPException(501, reason)
    lines = [line for event in body.events for line in to_lines(event)]
    if lines:
        _send(lines)
