"""/me/settings: each user's preferences, with defaults."""

from src.core import database
from src.identity.services import user_settings
from tests.conftest import signup

DEFAULTS = {
    "voice_mode": "auto",
    "wake_word": False,
    "wake_name": "BAIO",
    "talk_shortcut": "ctrl+alt",
    "learn_skills": True,
    "intro_done": False,
    "tour_done": False,
    "pc_folders": [],
    "delegate": "ask",
    "crew": {},
    "skills_off": [],
    "local_model": "",
    "brief": {
        "enabled": False,
        "at": "08:00",
        "days": [0, 1, 2, 3, 4],
        "timezone": "",
        "sections": [
            "agenda",
            "attention",
            "inbox",
            "tasks",
            "baio",
            "reminders",
            "weather",
            "news",
        ],
        "city": "",
        "country": "AO",
        "interests": [],
        "spoken": True,
        "call_me": "",
        "on_first_chat": False,
        "on_unlock": False,
        "evening": False,
        "evening_at": "18:00",
        "alerts": True,
        "quiet_from": "20:00",
        "quiet_to": "08:00",
    },
    "engine": "auto",
    "engine_where": "auto",
    "voice_name": "",
}


async def test_settings(settings, client):
    auth = await signup(client)
    assert (await client.get("/me/settings")).status_code == 401
    assert (await client.get("/me/settings", headers=auth)).json() == DEFAULTS

    r = await client.patch(
        "/me/settings", headers=auth, json={"wake_word": True, "voice_mode": "classic"}
    )
    assert r.json() == {**DEFAULTS, "wake_word": True, "voice_mode": "classic"}
    r = await client.patch("/me/settings", headers=auth, json={"learn_skills": False})
    assert r.json()["wake_word"] is True and r.json()["learn_skills"] is False

    for bad in (
        {"voice_mode": "telepatia"},
        {"wake_name": "Ei"},
        {"wake_name": "Alexa"},
        {"talk_shortcut": "CTRL ALT"},
    ):
        assert (await client.patch("/me/settings", headers=auth, json=bad)).status_code == 422

    # each user has their own; other modules read them with the defaults
    rui = await signup(client, username="rui", email="rui@empresa.ao")
    assert (await client.get("/me/settings", headers=rui)).json() == DEFAULTS
    me = (await client.get("/auth/me", headers=auth)).json()["id"]
    async with database.get_sessionmaker()() as db:
        assert (await user_settings(db, me)).voice_mode == "classic"
