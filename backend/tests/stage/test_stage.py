import json
import os
import time
from pathlib import Path

import pytest


async def test_config(stage_settings, client):
    assert (await client.get("/config")).json() == {
        "name": "Jarvis",
        "orbs": [
            {"title": "Notes", "kind": "notes"},
            {"title": "Props", "kind": "media"},
            {"title": "Ficheiros", "kind": "files"},
        ],
    }


async def test_presence(stage_settings, client, workspace: Path):
    assert (await client.get("/presence")).json() == {
        "state": "idle",
        "mood": "green",
        "wave": None,
    }

    state = workspace / "state" / "state"
    state.write_text("thinking\n")
    (workspace / "state" / "mood.json").write_text(json.dumps({"ts": time.time(), "mood": "amber"}))
    assert (await client.get("/presence")).json()["state"] == "thinking"
    assert (await client.get("/presence")).json()["mood"] == "amber"

    # a fresh waveform means speaking, even if the state file says otherwise
    wave = workspace / "state" / "wave.json"
    wave.write_text(json.dumps({"ts": time.time(), "samples": [0.1, 0.5]}))
    assert (await client.get("/presence")).json()["state"] == "speaking"
    assert (await client.get("/presence")).json()["wave"] == [0.1, 0.5]
    wave.write_text("[1, 2]")  # not an object: ignored
    old = time.time() - 3600  # a writer that died an hour ago
    os.utime(state, (old, old))
    assert (await client.get("/presence")).json()["state"] == "idle"


async def test_notes(stage_settings, client):
    tree = (await client.get("/tree?orb=0")).json()
    assert tree["name"] == "Notes"
    assert tree["notes"] == [{"title": "Welcome", "file": "0/Welcome.md"}]
    assert [d["name"] for d in tree["dirs"]] == ["Guide"]

    assert (await client.get("/note", params={"f": "0/Guide/Gestures.md"})).text == "# Gestures"
    assert (await client.get("/tree?orb=5")).status_code == 404


async def test_notes_folder_gone(stage_settings, client, workspace: Path):
    stage_settings.notes[0].path = workspace / "nope"
    assert (await client.get("/tree?orb=0")).status_code == 404


@pytest.mark.parametrize("f", ["0/../outside.md", "0/CLAUDE.md", "x/Welcome.md", "0/.."])
async def test_notes_jail(stage_settings, client, f: str):
    assert (await client.get("/note", params={"f": f})).status_code == 404


async def test_media(stage_settings, client, workspace: Path):
    props = (await client.get("/props")).json()
    dirs = {d["name"]: d for d in props["dirs"]}
    assert dirs["misc"]["items"] == ["misc/logo.png"]  # .txt is not media
    assert "models" in dirs  # empty, but has a README

    assert (await client.get("/media/misc/logo.png")).status_code == 200
    assert (await client.get("/media/misc/notes.txt")).status_code == 404
    assert (await client.get("/media/..%2Foutside.md")).status_code == 404

    stage_settings.media_dir = workspace / "nope"
    assert (await client.get("/props")).json() == {"name": "Props", "items": [], "dirs": []}


async def test_board_commands_reach_the_stage(stage_settings, client):
    r = await client.post("/cmd", json={"a": "add_card", "title": "HI", "x": 0.3})
    assert r.status_code == 204
    # wrong subfolder is forgiven when the file name is unique
    assert (await client.post("/cmd", json={"a": "add_img", "src": "logo.png"})).status_code == 204

    assert (await client.post("/state", content=b'{"items":[1]}')).json() == [
        {"a": "add_card", "title": "HI", "x": 0.3},
        {"a": "add_img", "src": "/media/misc/logo.png"},
    ]
    assert (await client.get("/state")).json() == {"items": [1]}
    assert (await client.post("/state", content=b"{}")).json() == []
    assert (await client.get("/state")).json() == {}


async def test_board_rejects_bad_commands(stage_settings, client):
    assert (await client.post("/cmd", json={"a": "rm -rf"})).status_code == 422
    r = await client.post("/cmd", json={"a": "add_img", "src": "../outside.md"})
    assert r.status_code == 400
    assert (await client.post("/cmd", json={"a": "open"})).status_code == 400
    assert (await client.post("/cmd", content=b"not json")).status_code == 422


async def test_board_sends_at_most_8_commands_per_poll(stage_settings, client):
    for i in range(10):
        await client.post("/cmd", json={"a": "add_card", "title": str(i)})
    assert len((await client.post("/state", content=b"{}")).json()) == 8
    assert len((await client.post("/state", content=b"{}")).json()) == 2


async def test_board_open(stage_settings, client, workspace: Path):
    r = await client.post("/cmd", json={"a": "open", "path": str(workspace / "notes")})
    assert r.status_code == 204
    assert (await client.post("/cmd", json={"a": "open", "path": "/etc"})).status_code == 403
    assert (await client.post("/state", content=b"{}")).json() == [
        {"a": "open", "path": str(workspace / "notes")}
    ]


async def test_this_pc_needs_a_session(stage_settings, client):
    from src.core.security import get_current_user
    from src.main import app

    del app.dependency_overrides[get_current_user]
    for method, path in [
        ("GET", "/state"),
        ("POST", "/state"),
        ("GET", "/fs/places"),
        ("GET", "/desktop"),
        ("POST", "/voice/token"),
    ]:
        assert (await client.request(method, path)).status_code == 401, path
    assert (await client.get("/presence")).status_code == 200  # the ring stays open
