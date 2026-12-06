"""Voice has the same tools as text, and the same confirmations: the yes comes from what
the client heard the user say, or from a click, never from the model."""

import datetime as dt
import uuid

import pytest
from sqlalchemy import select, update

from src.agents import voice
from src.agents.models import ToolCall
from src.core.database import get_sessionmaker
from tests.conftest import signup


@pytest.mark.parametrize(
    ("heard", "approve"),
    [
        ("Sim", True),
        ("eu aprovo", True),
        ("Aprovado, podes avançar", True),
        ("confirmo", True),
        ("Não", False),
        ("eu nego", False),
        ("recuso, cancela isso", False),
        ("não, pode avançar", None),  # both: ask again
        ("hmm, deixa ver", None),
        ("", None),
        ("vou para casa", None),  # "para" is not a refusal
    ],
)
def test_what_counts_as_an_answer(heard, approve):
    assert voice.decision(heard) is approve


async def _setup(client):
    auth = await signup(client)
    await client.post("/me/memories", headers=auth, json={"content": "Mora em Benguela"})
    chat_id = (await client.post("/chats", headers=auth, json={})).json()["id"]
    return auth, chat_id


async def _ask_forget(client, auth, chat_id) -> str:
    r = await client.post(
        "/voice/tools",
        headers=auth,
        json={"name": "forget", "args": {"fact": "Benguela"}, "chat_id": chat_id},
    )
    result = r.json()["result"]
    assert result["needs_confirmation"] is True
    assert result["what"] == "Esquecer: «Mora em Benguela»"
    assert "Nunca respondas por ele" in result["_nota"]
    return result["confirm_id"]


async def _memories(client, auth) -> list[str]:
    return [m["content"] for m in (await client.get("/me/memories", headers=auth)).json()]


async def test_a_spoken_yes_runs_it(settings, client):
    auth, chat_id = await _setup(client)
    confirm_id = await _ask_forget(client, auth, chat_id)
    assert await _memories(client, auth) == ["Mora em Benguela"]  # not yet

    def confirm(heard: str, **extra):
        body = {"name": "confirm_action", "args": {"confirm_id": confirm_id, **extra}}
        return client.post(
            "/voice/tools", headers=auth, json={**body, "chat_id": chat_id, "heard": heard}
        )

    # the model can't answer for the user: what it puts in args is not what was heard
    r = await confirm("hmm", heard_by_model="eu aprovo")
    assert "pergunta outra vez" in r.json()["result"]["error"]
    assert await _memories(client, auth) == ["Mora em Benguela"]

    r = await confirm("Sim, eu aprovo")
    assert r.json()["result"]["forgotten"] == "Mora em Benguela"
    assert r.json()["result"]["_confirmado"] == "aprovado por voz"
    assert await _memories(client, auth) == []
    r = await confirm("sim")  # answered once only
    assert "já não está à espera" in r.json()["result"]["error"]

    async with get_sessionmaker()() as db:
        call = await db.scalar(select(ToolCall).where(ToolCall.tool_name == "forget"))
    assert call.status == "done" and call.confirmed_at and "_waiting" not in call.result


async def test_a_spoken_no_and_the_screen(settings, client):
    auth, chat_id = await _setup(client)
    confirm_id = await _ask_forget(client, auth, chat_id)
    r = await client.post(
        "/voice/tools",
        headers=auth,
        json={"name": "confirm_action", "args": {"confirm_id": confirm_id}, "heard": "Eu nego"},
    )
    assert r.json()["result"]["error"] == "o utilizador recusou esta ação"
    assert await _memories(client, auth) == ["Mora em Benguela"]

    # Aprovo on the stage's circle (or the web's card): the click is the answer
    confirm_id = await _ask_forget(client, auth, chat_id)
    rui = await signup(client, username="rui", email="rui@empresa.ao")
    r = await client.post(f"/voice/confirm/{confirm_id}", headers=rui, json={"approve": True})
    assert "já não está à espera" in r.json()["result"]["error"]  # not Rui's
    r = await client.post(
        f"/voice/confirm/{confirm_id}", headers=auth, json={"approve": True, "chat_id": chat_id}
    )
    assert r.json()["result"]["_confirmado"] == "aprovado no ecrã"
    assert await _memories(client, auth) == []


async def test_an_old_confirmation_expires(settings, client):
    auth, chat_id = await _setup(client)
    confirm_id = await _ask_forget(client, auth, chat_id)
    async with get_sessionmaker()() as db:
        await db.execute(
            update(ToolCall)
            .where(ToolCall.id == uuid.UUID(confirm_id))
            .values(created_at=ToolCall.created_at - dt.timedelta(minutes=10))
        )
        await db.commit()
    r = await client.post(f"/voice/confirm/{confirm_id}", headers=auth, json={"approve": True})
    assert "expirada" in r.json()["result"]["error"]
    assert await _memories(client, auth) == ["Mora em Benguela"]
    r = await client.post(
        "/voice/tools",
        headers=auth,
        json={"name": "confirm_action", "args": {"confirm_id": "x"}, "heard": "sim"},
    )
    assert r.json()["result"]["error"] == "confirm_id inválido"


async def test_a_tool_that_fails_is_reported(settings, client, monkeypatch):
    auth, _ = await _setup(client)

    async def broken(ctx, args):
        raise RuntimeError("disco cheio")

    from dataclasses import replace

    from src.agents.tools import TOOLS

    monkeypatch.setitem(TOOLS, "remember", replace(TOOLS["remember"], run=broken))
    r = await client.post(
        "/voice/tools", headers=auth, json={"name": "remember", "args": {"fact": "x"}}
    )
    assert r.json()["result"]["error"] == "a ferramenta falhou: disco cheio"
