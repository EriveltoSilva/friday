"""The classic voice on the server: Whisper and Piper, always fake here."""

import io
import sys
import wave
from types import SimpleNamespace

import pytest

from src.voice import local
from tests.conftest import signup


def wav(seconds: float = 1.0, rate: int = 16000, channels: int = 1) -> bytes:
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(b"\x00\x00" * int(rate * seconds) * channels)
    return out.getvalue()


@pytest.fixture
def models(monkeypatch):
    seen: dict = {}

    class Whisper:
        def transcribe(self, audio, **kw):
            seen["samples"] = len(audio)
            seen["language"] = kw["language"]
            return [SimpleNamespace(text=" Olá "), SimpleNamespace(text="BAIO. ")], None

    class Piper:
        def synthesize_wav(self, text, w):
            seen["said"] = text
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(22050)
            w.writeframes(b"\x00\x00" * 10)

    monkeypatch.setattr(local, "_whisper", lambda *a: Whisper())
    monkeypatch.setattr(local, "_piper", lambda *a: Piper())
    return seen


async def test_transcribe(settings, client, models):
    pytest.importorskip("numpy")  # the voice extra (CI runs without it)
    assert (await client.post("/voice/transcribe", content=wav())).status_code == 401
    auth = await signup(client)
    r = await client.post("/voice/transcribe", headers=auth, content=wav(1.5))
    assert r.json() == {"text": "Olá BAIO.", "seconds": 1.5}
    assert models["samples"] == 24000 and models["language"] == "pt"

    for bad in (b"nada", wav(rate=44100), wav(channels=2), wav(61)):
        r = await client.post("/voice/transcribe", headers=auth, content=bad)
        assert r.status_code == 400, bad[:8]


async def test_noise_is_not_a_sentence(settings, client, monkeypatch):
    monkeypatch.setattr(local, "_transcribe", lambda s, f: "Legendas pela comunidade Amara.org")
    auth = await signup(client)
    r = await client.post("/voice/transcribe", headers=auth, content=wav())
    assert r.json()["text"] == ""


async def test_speak(settings, client, models):
    auth = await signup(client)
    r = await client.post("/voice/speak", headers=auth, json={"text": "Bom   dia,\nAna."})
    assert r.status_code == 200 and r.headers["content-type"] == "audio/wav"
    assert r.content.startswith(b"RIFF") and models["said"] == "Bom dia, Ana."
    assert (await client.post("/voice/speak", headers=auth, json={"text": ""})).status_code == 422
    assert (
        await client.post("/voice/speak", headers=auth, json={"text": "   "})
    ).status_code == 400


async def test_not_installed(client, monkeypatch, settings):
    monkeypatch.setitem(sys.modules, "faster_whisper", None)
    monkeypatch.setitem(sys.modules, "piper_tts", None)
    local._whisper.cache_clear()
    local._piper.cache_clear()
    auth = await signup(client)
    r = await client.post("/voice/transcribe", headers=auth, content=wav())
    assert r.status_code == 501 and "extra voice" in r.json()["detail"]
    r = await client.post("/voice/speak", headers=auth, json={"text": "olá"})
    assert r.status_code == 501
    local._whisper.cache_clear()
    local._piper.cache_clear()


def test_a_voice_is_downloaded_once(tmp_path, monkeypatch):
    got: list[str] = []

    def retrieve(url, path):
        got.append(url)
        path.write_bytes(b"x")

    class Voice:
        @staticmethod
        def load(model):
            return model

    monkeypatch.setattr("urllib.request.urlretrieve", retrieve)
    monkeypatch.setitem(sys.modules, "piper_tts", SimpleNamespace(PiperVoice=Voice))
    local._piper.cache_clear()
    model = local._piper("pt_PT-tugão-medium", str(tmp_path))
    local._piper.cache_clear()
    assert model == tmp_path / "pt_PT-tugão-medium.onnx" and model.exists()
    assert got[1].endswith("pt/pt_PT/tug%C3%A3o/medium/pt_PT-tug%C3%A3o-medium.onnx")
    assert (tmp_path / "pt_PT-tugão-medium.onnx.json").exists()
    local._piper("pt_PT-tugão-medium", str(tmp_path))
    local._piper.cache_clear()
    assert len(got) == 2  # already there: not again
