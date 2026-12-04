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
    )
    app.dependency_overrides[get_settings] = lambda: settings
    board.commands.clear()
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_stage_and_config(client: TestClient):
    assert client.get("/stage.html").headers["cache-control"] == "no-store"
    assert client.get("/config").json() == {
        "name": "Jarvis",
        "orbs": [{"title": "Notes", "kind": "notes"}, {"title": "Props", "kind": "media"}],
    }


def test_presence(client: TestClient, workspace: Path):
    assert client.get("/presence").json() == {"state": "idle", "mood": "green", "wave": None}

    state = workspace / "state" / "state"
    state.write_text("thinking\n")
    assert client.get("/presence").json()["state"] == "thinking"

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
