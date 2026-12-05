"""The assistant's live state, shown by the ring.

Anything can drive it by writing small files in `state_dir`:
  state      one word: idle | listening | thinking | speaking
  mood.json  {"mood": "green" | "amber" | "red", "ts": <unix time>}
  wave.json  {"samples": [0..1 x 64], "ts": <unix time>}
e.g. a Claude Code hook: `printf thinking > data/state/state`.
Missing or broken files simply mean idle.
"""

import json
import time
from pathlib import Path

from src.stage.schemas import PresenceResponse

STATES = ("idle", "listening", "thinking", "speaking")
MOOD_FRESH_S = 45
WAVE_FRESH_S = 0.6


def _read_json(path: Path) -> dict | None:
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def read_presence(state_dir: Path, timeout_s: float) -> PresenceResponse:
    presence = PresenceResponse()
    now = time.time()

    try:
        state_file = state_dir / "state"
        state = state_file.read_text().strip().lower()
        age = now - state_file.stat().st_mtime
        # Only the writer finishing writes "idle"; if it crashed mid-turn the
        # state would be stuck forever, so stale states decay to idle.
        if state in STATES and (state == "idle" or age < timeout_s):
            presence.state = state  # type: ignore[assignment]
    except OSError:
        pass

    mood = _read_json(state_dir / "mood.json")
    if mood and now - float(mood.get("ts", 0)) < MOOD_FRESH_S:
        presence.mood = mood.get("mood", "green")

    # A fresh waveform IS speech, whatever the state file says: a stray
    # writer can stomp the state mid-sentence, the audio can't lie.
    wave = _read_json(state_dir / "wave.json")
    if wave and now - float(wave.get("ts", 0)) < WAVE_FRESH_S and wave.get("samples"):
        presence.state = "speaking"
        presence.wave = wave["samples"][:64]

    return presence
