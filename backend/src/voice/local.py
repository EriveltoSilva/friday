"""The classic voice's two halves on this server, without Google: speech to text
(faster-whisper) and text to speech (Piper). Optional: `uv sync --extra voice`.

    transcribe(settings, wav) -> Heard(text, seconds)     16 kHz mono 16-bit WAV in
    speak(settings, text) -> bytes                         a WAV out

Each model is loaded once, on first use (the Whisper model and the Piper voice are
downloaded then, into the Hugging Face cache and `voice_models_dir`), and runs in a
thread so the event loop keeps serving. One transcription and one synthesis at a time:
they use every core already, and a queue is fairer than thrashing.
"""

import asyncio
import io
import re
import threading
import wave
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from src.core.config import Settings
from src.core.exceptions import BadRequestException, NotConfiguredException

MAX_SECONDS = 60  # one utterance
MAX_SPEAK = 600  # characters in one sentence to speak
RATE = 16000
INSTALL = "a voz clássica não está instalada no servidor (uv sync --extra voice)"

_stt_lock = threading.Lock()
_tts_lock = threading.Lock()


@dataclass
class Heard:
    text: str
    seconds: float


def read_wav(data: bytes) -> float:
    """Check it is a 16 kHz mono 16-bit WAV of at most MAX_SECONDS; its length in seconds."""
    if len(data) > MAX_SECONDS * RATE * 2 + 1024:
        raise BadRequestException(f"no máximo {MAX_SECONDS} segundos de cada vez")
    try:
        with wave.open(io.BytesIO(data)) as w:
            if (w.getframerate(), w.getnchannels(), w.getsampwidth()) != (RATE, 1, 2):
                raise BadRequestException("o áudio tem de ser WAV de 16 kHz, mono, 16 bits")
            seconds = w.getnframes() / RATE
    except (wave.Error, EOFError) as e:
        raise BadRequestException("isto não é um ficheiro WAV") from e
    if seconds > MAX_SECONDS:
        raise BadRequestException(f"no máximo {MAX_SECONDS} segundos de cada vez")
    return seconds


@cache
def _whisper(model: str, device: str, compute: str):
    try:
        from faster_whisper import WhisperModel
    except ImportError as e:
        raise NotConfiguredException(INSTALL) from e
    return WhisperModel(model, device=device, compute_type=compute)


@cache
def _piper(voice: str, folder: str):
    try:
        from piper_tts import PiperVoice
    except ImportError as e:
        raise NotConfiguredException(INSTALL) from e
    model = Path(folder) / f"{voice}.onnx"
    if not model.exists():
        _download_voice(voice, model)
    return PiperVoice.load(model)


VOICES = "https://huggingface.co/rhasspy/piper-voices/resolve/main/"


def _download_voice(voice: str, model: Path) -> None:
    """A Piper voice (model + config) from rhasspy/piper-voices. Piper's own downloader
    can't ask for a name with accents in it (tugão), so it is done here."""
    import urllib.parse
    import urllib.request

    lang, name, quality = voice.split("-", 2)
    path = f"{lang.split('_')[0]}/{lang}/{name}/{quality}/{voice}"
    model.parent.mkdir(parents=True, exist_ok=True)
    for ext in (".onnx.json", ".onnx"):
        url = VOICES + urllib.parse.quote(path + ext)
        part = model.with_name(model.name.removesuffix(".onnx") + ext + ".part")
        urllib.request.urlretrieve(url, part)
        part.rename(part.with_suffix(""))


def _transcribe(settings: Settings, data: bytes) -> str:
    model = _whisper(settings.stt_model, settings.stt_device, settings.stt_compute)
    import numpy as np  # comes with faster-whisper

    with wave.open(io.BytesIO(data)) as w:
        frames = w.readframes(w.getnframes())
    audio = np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0
    with _stt_lock:
        segments, _ = model.transcribe(
            audio,
            language=settings.voice_language.split("-")[0] or None,
            beam_size=1,  # speed over the last bit of accuracy: someone is waiting
            vad_filter=True,  # silence and noise make Whisper invent sentences
            condition_on_previous_text=False,
        )
        return " ".join(s.text.strip() for s in segments).strip()


def _speak(settings: Settings, text: str) -> bytes:
    voice = _piper(settings.tts_voice, str(settings.voice_models_dir))
    out = io.BytesIO()
    with _tts_lock, wave.open(out, "wb") as w:
        voice.synthesize_wav(text, w)
    return out.getvalue()


# what Whisper says when it heard only noise, music or silence
HALLUCINATIONS = re.compile(
    r"(?i)^\W*(legendas? (pela|por) .*|obrigad[oa] por (assistir|ver).*|subtitles? by .*|"
    r"thanks? for watching.*|\.+|música|♪+)\W*$"
)


def _transcribe_any(settings: Settings, data: bytes) -> str:
    """Any audio file (a voice note: OGG/Opus, MP4...), decoded by faster-whisper itself."""
    model = _whisper(settings.stt_model, settings.stt_device, settings.stt_compute)
    with _stt_lock:
        segments, _ = model.transcribe(
            io.BytesIO(data), language=settings.voice_language.split("-")[0] or None,
            beam_size=1, vad_filter=True, condition_on_previous_text=False,
        )  # fmt: skip
        return " ".join(s.text.strip() for s in segments).strip()


async def transcribe_note(settings: Settings, data: bytes) -> str:
    text = await asyncio.to_thread(_transcribe_any, settings, data)
    return "" if HALLUCINATIONS.match(text) else text


async def transcribe(settings: Settings, data: bytes) -> Heard:
    seconds = read_wav(data)
    text = await asyncio.to_thread(_transcribe, settings, data)
    if HALLUCINATIONS.match(text):
        text = ""
    return Heard(text=text, seconds=round(seconds, 2))


async def speak(settings: Settings, text: str) -> bytes:
    text = " ".join(text.split())
    if not text:
        raise BadRequestException("nada para dizer")
    if len(text) > MAX_SPEAK:
        raise BadRequestException(f"no máximo {MAX_SPEAK} caracteres de cada vez")
    return await asyncio.to_thread(_speak, settings, text)
