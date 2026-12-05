import json
import os
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from assistant import board
from assistant.config import NotesFolder, Settings, get_settings
from assistant.main import app


@pytest.fixture
def workspace(tmp_path: Path) -> Path:
    notes = tmp_path / "notes"
    (notes / "Guide").mkdir(parents=True)
    (notes / "Guide" / "Gestures.md").write_text("# Gestures")
    (notes / "Welcome.md").write_text("hello")
    (notes / "CLAUDE.md").write_text("agent config")
    (notes / ".hidden").mkdir()
    (notes / ".hidden" / "secret.md").write_text("no")

    media = tmp_path / "media"
    (media / "misc").mkdir(parents=True)
    (media / "misc" / "logo.png").write_bytes(b"\x89PNG")
    (media / "misc" / "notes.txt").write_text("not media")
    (media / "models").mkdir()
    (media / "models" / "README.md").write_text("drop .glb here")

    (tmp_path / "frontend").mkdir()
    (tmp_path / "frontend" / "stage.html").write_text("<html></html>")
    (tmp_path / "state").mkdir()
    (tmp_path / "outside.md").write_text("secret")
    return tmp_path


@pytest.fixture
def client(workspace: Path):
    settings = Settings(
        name="Jarvis",
        notes=[NotesFolder(title="Notes", path=workspace / "notes")],
        media_dir=workspace / "media",
        state_dir=workspace / "state",
        frontend_dir=workspace / "frontend",
        files_root=workspace,
        desktop_control=False,  # tests never touch the real mouse
        gemini_api_key=None,  # nor the real Gemini key in backend/.env
        persona_file=workspace / "notes" / "CLAUDE.md",
    )
    app.dependency_overrides[get_settings] = lambda: settings
    board.commands.clear()
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_stage_and_config(client: TestClient):
    assert client.get("/stage.html").headers["cache-control"] == "no-store"
    assert client.get("/config").json() == {
        "name": "Jarvis",
        "orbs": [
            {"title": "Notes", "kind": "notes"},
            {"title": "Props", "kind": "media"},
            {"title": "Ficheiros", "kind": "files"},
        ],
    }


def test_presence(client: TestClient, workspace: Path):
    assert client.get("/presence").json() == {"state": "idle", "mood": "green", "wave": None}

    state = workspace / "state" / "state"
    state.write_text("thinking\n")
    assert client.get("/presence").json()["state"] == "thinking"

    # a fresh waveform means speaking, even if the state file says otherwise
    wave = workspace / "state" / "wave.json"
    wave.write_text(json.dumps({"ts": time.time(), "samples": [0.1, 0.5]}))
    assert client.get("/presence").json() == {
        "state": "speaking",
        "mood": "green",
        "wave": [0.1, 0.5],
    }
    wave.unlink()

    old = time.time() - 3600  # a writer that died an hour ago
    os.utime(state, (old, old))
    assert client.get("/presence").json()["state"] == "idle"


def test_notes(client: TestClient):
    tree = client.get("/tree?orb=0").json()
    assert tree["name"] == "Notes"
    assert tree["notes"] == [{"title": "Welcome", "file": "0/Welcome.md"}]
    assert [d["name"] for d in tree["dirs"]] == ["Guide"]

    assert client.get("/note", params={"f": "0/Guide/Gestures.md"}).text == "# Gestures"
    assert client.get("/tree?orb=5").status_code == 404


@pytest.mark.parametrize("f", ["0/../outside.md", "0/CLAUDE.md", "x/Welcome.md", "0/.."])
def test_notes_jail(client: TestClient, f: str):
    assert client.get("/note", params={"f": f}).status_code == 404


def test_media(client: TestClient):
    props = client.get("/props").json()
    dirs = {d["name"]: d for d in props["dirs"]}
    assert dirs["misc"]["items"] == ["misc/logo.png"]  # .txt is not media
    assert "models" in dirs  # empty, but has a README

    assert client.get("/media/misc/logo.png").status_code == 200
    assert client.get("/media/misc/notes.txt").status_code == 404
    assert client.get("/media/..%2Foutside.md").status_code == 404


def test_board_commands_reach_the_stage(client: TestClient):
    assert client.post("/cmd", json={"a": "add_card", "title": "HI", "x": 0.3}).status_code == 204
    # wrong subfolder is forgiven when the file name is unique
    assert client.post("/cmd", json={"a": "add_img", "src": "logo.png"}).status_code == 204

    assert client.post("/state", content=b'{"items":[1]}').json() == [
        {"a": "add_card", "title": "HI", "x": 0.3},
        {"a": "add_img", "src": "/media/misc/logo.png"},
    ]
    assert client.post("/state", content=b"{}").json() == []
    assert client.get("/state").json() == {}


def test_board_rejects_bad_commands(client: TestClient):
    assert client.post("/cmd", json={"a": "rm -rf"}).status_code == 422
    assert client.post("/cmd", json={"a": "add_img", "src": "../outside.md"}).status_code == 400
    assert client.post("/cmd", content=b"not json").status_code == 422


def test_board_sends_at_most_8_commands_per_poll(client: TestClient):
    for i in range(10):
        client.post("/cmd", json={"a": "add_card", "title": str(i)})
    assert len(client.post("/state", content=b"{}").json()) == 8
    assert len(client.post("/state", content=b"{}").json()) == 2


# ---------------------------------------------------------------- file explorer


def test_fs_list(client: TestClient, workspace: Path):
    (workspace / ".secret").write_text("x")
    listing = client.get("/fs/list", params={"path": str(workspace)}).json()
    names = [e["name"] for e in listing["entries"]]
    assert names[:4] == ["frontend", "media", "notes", "state"]  # folders first
    assert "outside.md" in names and ".secret" not in names
    assert listing["hidden"] == 1
    md = next(e for e in listing["entries"] if e["name"] == "outside.md")
    assert (md["kind"], md["dir"], md["size"]) == ("markdown", False, 6)

    shown = client.get("/fs/list", params={"path": str(workspace), "hidden": True}).json()
    assert ".secret" in [e["name"] for e in shown["entries"]]


def test_fs_read(client: TestClient, workspace: Path):
    (workspace / "blob.bin").write_bytes(b"\x00\x01\x02")
    text = client.get("/fs/text", params={"path": str(workspace / "notes/Welcome.md")})
    assert text.text == "hello" and text.headers["x-truncated"] == "0"
    assert client.get("/fs/text", params={"path": str(workspace / "blob.bin")}).status_code == 415
    raw = client.get("/fs/raw", params={"path": str(workspace / "media/misc/logo.png")})
    assert raw.status_code == 200 and raw.headers["content-type"] == "image/png"
    stat = client.get("/fs/stat", params={"path": str(workspace / "notes")}).json()
    assert stat["dir"] and stat["kind"] == "dir"


@pytest.mark.parametrize("path", ["/etc/passwd", "../", "/nope/x.md"])
def test_fs_jail(client: TestClient, workspace: Path, path: str):
    status = client.get("/fs/list", params={"path": path}).status_code
    assert status in (403, 404)


def test_fs_open_uses_the_system(client: TestClient, workspace: Path, monkeypatch):
    opened = []
    monkeypatch.setattr("assistant.files.open_with_system", opened.append)
    target = workspace / "outside.md"
    assert client.post("/fs/open", json={"path": str(target)}).status_code == 204
    assert opened == [target]
    # a cross-site form post (text/plain) is not accepted
    assert (
        client.post(
            "/fs/open", content=b'{"path":"/"}', headers={"content-type": "text/plain"}
        ).status_code
        == 422
    )


def test_board_open(client: TestClient, workspace: Path):
    assert (
        client.post("/cmd", json={"a": "open", "path": str(workspace / "notes")}).status_code == 204
    )
    assert client.post("/cmd", json={"a": "open", "path": "/etc"}).status_code == 403
    assert client.post("/state", content=b"{}").json() == [
        {"a": "open", "path": str(workspace / "notes")}
    ]


# ---------------------------------------------------------------- desktop control


def test_desktop_off(client: TestClient):
    assert client.get("/desktop").json()["available"] is False
    assert (
        client.post("/desktop", json={"events": [{"t": "click", "b": "left"}]}).status_code == 501
    )


def test_desktop_events_become_helper_lines(client: TestClient, monkeypatch):
    sent: list[list[str]] = []
    monkeypatch.setattr("assistant.desktop.unavailable_reason", lambda settings: "")
    monkeypatch.setattr("assistant.desktop._send", sent.append)
    events = [
        {"t": "move", "x": 0.5, "y": 0.25},
        {"t": "click", "b": "right"},
        {"t": "wheel", "dy": -240},
        {"t": "keys", "keys": "Ctrl+Shift+Left"},
        {"t": "type", "text": "olá"},
    ]
    assert client.post("/desktop", json={"events": events}).status_code == 204
    assert sent == [["m 0.50000 0.25000", "d R", "u R", "w -240", "k 17 16 37e", "t b2zDoQ=="]]
    assert {"title": "Computador", "kind": "desktop"} in client.get("/config").json()["orbs"]


@pytest.mark.parametrize(
    "event",
    [{"t": "move", "x": 1.5, "y": 0}, {"t": "keys", "keys": "ctrl+nope"}, {"t": "rm"}],
)
def test_desktop_rejects_bad_events(client: TestClient, monkeypatch, event: dict):
    monkeypatch.setattr("assistant.desktop.unavailable_reason", lambda settings: "")
    monkeypatch.setattr("assistant.desktop._send", lambda lines: None)
    assert client.post("/desktop", json={"events": [event]}).status_code in (400, 422)


def test_voice_needs_a_key(client: TestClient):
    assert client.post("/voice/token").status_code == 501
    assert "voice" not in [o["kind"] for o in client.get("/config").json()["orbs"]]


def test_voice_token_locks_the_config(client: TestClient, monkeypatch):
    from pydantic import SecretStr

    from assistant import voice

    settings = app.dependency_overrides[get_settings]()
    settings.gemini_api_key = SecretStr("server-key")
    seen: dict = {}

    class FakeTokens:
        def create(self, config):
            seen["config"] = config
            return type("T", (), {"name": "auth_tokens/abc"})()

    class FakeClient:
        def __init__(self, api_key, http_options):
            seen["key"] = api_key
            self.auth_tokens = FakeTokens()

    monkeypatch.setattr(voice.genai, "Client", FakeClient)
    body = client.post("/voice/token").json()
    assert body["token"] == "auth_tokens/abc"
    assert "server-key" not in json.dumps(body)  # the real key never reaches the browser
    assert seen["key"] == "server-key"
    cfg = seen["config"]
    assert cfg["uses"] == 1
    assert cfg["live_connect_constraints"]["model"] == settings.voice_model
    live = cfg["live_connect_constraints"]["config"]
    assert live["system_instruction"].startswith("agent config")
    assert live["speech_config"]["language_code"] == "pt-PT"
    names = [t["name"] for t in live["tools"][0]["function_declarations"]]
    assert "open_path" in names and "end_conversation" in names
    assert {"title": "Voz", "kind": "voice"} in client.get("/config").json()["orbs"]
