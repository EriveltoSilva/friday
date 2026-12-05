import pytest

from src.core.config import Settings
from src.stage.services import desktop_services


async def test_desktop_off(stage_settings, client):
    assert (await client.get("/desktop")).json()["available"] is False
    r = await client.post("/desktop", json={"events": [{"t": "click", "b": "left"}]})
    assert r.status_code == 501


async def test_events_become_helper_lines(stage_settings, client, monkeypatch):
    sent: list[list[str]] = []
    monkeypatch.setattr(desktop_services, "unavailable_reason", lambda settings: "")
    monkeypatch.setattr(desktop_services, "_send", sent.append)
    events = [
        {"t": "move", "x": 0.5, "y": 0.25},
        {"t": "click", "b": "right"},
        {"t": "down"},
        {"t": "wheel", "dy": -240},
        {"t": "keys", "keys": "Ctrl+Shift+Left"},
        {"t": "type", "text": "olá"},
        {"t": "type", "text": ""},
    ]
    assert (await client.post("/desktop", json={"events": events})).status_code == 204
    assert sent == [
        ["m 0.50000 0.25000", "d R", "u R", "d L", "w -240", "k 17 16 37e", "t b2zDoQ=="]
    ]
    assert {"title": "Computador", "kind": "desktop"} in (await client.get("/config")).json()[
        "orbs"
    ]


@pytest.mark.parametrize(
    "event",
    [{"t": "move", "x": 1.5, "y": 0}, {"t": "keys", "keys": "ctrl+nope"}, {"t": "rm"}],
)
async def test_rejects_bad_events(stage_settings, client, monkeypatch, event: dict):
    monkeypatch.setattr(desktop_services, "unavailable_reason", lambda settings: "")
    monkeypatch.setattr(desktop_services, "_send", lambda lines: None)
    assert (await client.post("/desktop", json={"events": [event]})).status_code in (400, 422)


def test_unavailable_reason(monkeypatch):
    s = Settings(desktop_control=True)
    monkeypatch.setattr(desktop_services.platform, "system", lambda: "Linux")
    monkeypatch.setattr(desktop_services.platform, "release", lambda: "6.6-generic")
    assert "Windows" in desktop_services.unavailable_reason(s)
    monkeypatch.setattr(desktop_services.platform, "release", lambda: "6.6-microsoft-WSL2")
    monkeypatch.setattr(desktop_services.shutil, "which", lambda name: None)
    assert "powershell" in desktop_services.unavailable_reason(s)
    monkeypatch.setattr(desktop_services.shutil, "which", lambda name: "/x/powershell.exe")
    assert desktop_services.unavailable_reason(s) == ""
