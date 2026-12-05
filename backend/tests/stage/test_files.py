import subprocess
from pathlib import Path

import pytest

from src.stage.services import files_services


async def test_list(stage_settings, client, workspace: Path):
    (workspace / ".secret").write_text("x")
    (workspace / "Makefile").write_text("all:")
    (workspace / "data.bin").write_bytes(b"x")
    listing = (await client.get("/fs/list", params={"path": str(workspace)})).json()
    names = [e["name"] for e in listing["entries"]]
    assert names[:4] == ["media", "notes", "state", "data.bin"]  # folders first
    assert "outside.md" in names and ".secret" not in names
    assert listing["hidden"] == 1
    kinds = {e["name"]: e["kind"] for e in listing["entries"]}
    assert (kinds["outside.md"], kinds["Makefile"], kinds["data.bin"]) == (
        "markdown",
        "text",
        "other",
    )
    md = next(e for e in listing["entries"] if e["name"] == "outside.md")
    assert (md["dir"], md["size"]) == (False, 6)

    shown = (await client.get("/fs/list", params={"path": str(workspace), "hidden": True})).json()
    assert ".secret" in [e["name"] for e in shown["entries"]]
    r = await client.get("/fs/list", params={"path": str(workspace / "outside.md")})
    assert r.status_code == 400


async def test_read(stage_settings, client, workspace: Path):
    (workspace / "blob.bin").write_bytes(b"\x00\x01\x02")
    text = await client.get("/fs/text", params={"path": str(workspace / "notes/Welcome.md")})
    assert text.text == "hello" and text.headers["x-truncated"] == "0"
    r = await client.get("/fs/text", params={"path": str(workspace / "blob.bin")})
    assert r.status_code == 415
    assert (await client.get("/fs/text", params={"path": str(workspace)})).status_code == 400
    raw = await client.get("/fs/raw", params={"path": str(workspace / "media/misc/logo.png")})
    assert raw.status_code == 200 and raw.headers["content-type"] == "image/png"
    assert (await client.get("/fs/raw", params={"path": str(workspace)})).status_code == 400
    stat = (await client.get("/fs/stat", params={"path": str(workspace / "notes")})).json()
    assert stat["dir"] and stat["kind"] == "dir"


async def test_places_and_windows_paths(stage_settings, client, workspace: Path):
    places = (await client.get("/fs/places")).json()
    assert all(p["path"].startswith(str(workspace)) for p in places)  # only under files_root
    r = await client.get("/fs/stat", params={"path": "C:\\Windows"})
    assert r.status_code in (403, 404)  # /mnt/c/Windows: outside the workspace


@pytest.mark.parametrize("path", ["/etc/passwd", "../", "/nope/x.md"])
async def test_jail(stage_settings, client, path: str):
    status = (await client.get("/fs/list", params={"path": path})).status_code
    assert status in (403, 404)


async def test_open_uses_the_system(stage_settings, client, workspace: Path, monkeypatch):
    opened = []
    monkeypatch.setattr(files_services, "open_with_system", opened.append)
    target = workspace / "outside.md"
    assert (await client.post("/fs/open", json={"path": str(target)})).status_code == 204
    assert opened == [target]
    # a cross-site form post (text/plain) is not accepted
    r = await client.post(
        "/fs/open", content=b'{"path":"/"}', headers={"content-type": "text/plain"}
    )
    assert r.status_code == 422

    def broken(path):
        raise OSError("sem xdg-open")

    monkeypatch.setattr(files_services, "open_with_system", broken)
    assert (await client.post("/fs/open", json={"path": str(target)})).status_code == 501


def test_open_with_system_picks_the_opener(monkeypatch, tmp_path: Path):
    started = []
    monkeypatch.setattr(files_services.subprocess, "Popen", lambda cmd, **kw: started.append(cmd))
    monkeypatch.setattr(files_services.platform, "system", lambda: "Linux")
    monkeypatch.setattr(files_services.platform, "release", lambda: "6.6-generic")
    files_services.open_with_system(tmp_path)
    monkeypatch.setattr(files_services.platform, "system", lambda: "Darwin")
    files_services.open_with_system(tmp_path)
    monkeypatch.setattr(files_services.platform, "system", lambda: "Linux")
    monkeypatch.setattr(files_services.platform, "release", lambda: "6.6-microsoft-standard-WSL2")
    monkeypatch.setattr(files_services.shutil, "which", lambda name: None)
    monkeypatch.setattr(
        files_services.subprocess,
        "run",
        lambda *a, **kw: subprocess.CompletedProcess(a, 0, stdout="C:\\x\n"),
    )
    files_services.open_with_system(tmp_path)
    monkeypatch.setattr(files_services.shutil, "which", lambda name: "/usr/bin/wslview")
    files_services.open_with_system(tmp_path)
    assert [c[0] for c in started] == ["xdg-open", "open", "explorer.exe", "wslview"]
    assert started[2] == ["explorer.exe", "C:\\x"]
