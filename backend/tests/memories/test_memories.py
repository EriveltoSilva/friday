"""What the BAIO knows about me: the page, the extraction, the search."""

import asyncio

from src.agents import memory, runtime
from tests.conftest import signup


async def test_my_memories(settings, client):
    auth = await signup(client)
    r = await client.post(
        "/me/memories", headers=auth, json={"content": "Trabalha na DSI", "category": "funcao"}
    )
    assert r.status_code == 201
    fact = r.json()
    assert (fact["category"], fact["learned"], fact["pinned"]) == ("funcao", False, False)

    r = await client.post("/me/memories", headers=auth, json={"content": "Conta 0040 1234 5678 9"})
    assert r.status_code == 400  # sensitive: never kept

    r = await client.patch(
        f"/me/memories/{fact['id']}",
        headers=auth,
        json={"content": "Trabalha na DTI", "pinned": True, "category": "projeto"},
    )
    assert (r.json()["content"], r.json()["pinned"], r.json()["category"]) == (
        "Trabalha na DTI", True, "projeto",
    )  # fmt: skip
    r = await client.patch(
        f"/me/memories/{fact['id']}", headers=auth, json={"content": "NIF 123456789"}
    )
    assert r.status_code == 400

    # nobody else sees it
    rui = await signup(client, username="rui", email="rui@empresa.ao")
    assert (await client.get("/me/memories", headers=rui)).json() == []
    assert (await client.delete(f"/me/memories/{fact['id']}", headers=rui)).status_code == 404

    await client.post("/me/memories", headers=auth, json={"content": "Gosta de respostas curtas"})
    assert len((await client.get("/me/memories", headers=auth)).json()) == 2
    assert (await client.delete(f"/me/memories/{fact['id']}", headers=auth)).status_code == 204
    assert len((await client.get("/me/memories", headers=auth)).json()) == 1
    assert (await client.delete("/me/memories", headers=auth)).status_code == 204
    assert (await client.get("/me/memories", headers=auth)).json() == []


async def test_the_agent_learns_and_uses_facts(settings, client, agent):
    auth = await signup(client)
    chat_id = (await client.post("/chats", headers=auth, json={})).json()["id"]
    agent["memory"] = (
        '```json\n[{"op": "add", "category": "projeto", "content": "Trabalha no projeto Kwanza"},'
        ' {"op": "add", "category": "outro", "content": "Cartão 4111 1111 1111 1111"},'
        ' {"op": "add", "category": "inventada", "content": "x"}]\n```'
    )
    question = "Estou a trabalhar no projeto Kwanza, ajuda-me com o plano"
    await client.post(f"/chats/{chat_id}/messages", headers=auth, json={"content": question})
    facts = (await client.get("/me/memories", headers=auth)).json()
    assert [(f["content"], f["learned"]) for f in facts] == [("Trabalha no projeto Kwanza", True)]

    # the next answer knows it
    agent["memory"] = "[]"
    await client.post(
        f"/chats/{chat_id}/messages", headers=auth, json={"content": "Como vai o Kwanza?"}
    )
    assert "Trabalha no projeto Kwanza" in agent["stream"][-1]["system"]

    # update and delete what it knew
    agent["memory"] = '[{"op": "update", "id": "1", "content": "Lidera o projeto Kwanza"}]'
    await client.post(
        f"/chats/{chat_id}/messages", headers=auth, json={"content": "Agora lidero o Kwanza todo"}
    )
    facts = (await client.get("/me/memories", headers=auth)).json()
    assert [f["content"] for f in facts] == ["Lidera o projeto Kwanza"]
    agent["memory"] = '[{"op": "delete", "id": "1"}]'
    await client.post(
        f"/chats/{chat_id}/messages", headers=auth, json={"content": "Já não estou no Kwanza"}
    )
    assert (await client.get("/me/memories", headers=auth)).json() == []

    # "olá" teaches nothing; broken JSON is ignored; memory off is off
    agent["memory"] = "não é json"

    def asked():
        return sum("memória de longo prazo" in p for p in agent["complete"])

    before = asked()
    await client.post(f"/chats/{chat_id}/messages", headers=auth, json={"content": "olá"})
    assert asked() == before
    await client.post(
        f"/chats/{chat_id}/messages", headers=auth, json={"content": "Uma pergunta comprida"}
    )
    settings.memory_enabled = False
    await client.post(
        f"/chats/{chat_id}/messages", headers=auth, json={"content": "Outra pergunta comprida"}
    )
    assert "O que sabes" not in agent["stream"][-1]["system"]


async def test_search_by_meaning(settings, client, monkeypatch):
    async def embed(s, text):
        return [1.0 if "café" in text else 0.0, 1.0] + [0.0] * 766

    monkeypatch.setattr(runtime, "embed", embed)
    auth = await signup(client)
    for fact in ["Bebe café sem açúcar", "Trabalha em Luanda", "Gosta de tabelas"]:
        await client.post("/me/memories", headers=auth, json={"content": fact})
    from sqlalchemy import select

    from src.core.database import get_sessionmaker
    from src.identity.models import User

    async with get_sessionmaker()() as db:
        user = (await db.scalars(select(User))).one()
        settings.memory_context_chars = 30  # room for one fact
        found = await memory.relevant_facts(db, settings, user.id, "um café?")
        assert [f.content for f in found] == ["Bebe café sem açúcar"]


def test_sensitive_numbers():
    assert memory.is_sensitive("IBAN AO06 0040 0000 1234 5678 1012 3")
    assert not memory.is_sensitive("Reunião às 10h30 de 2026")
    assert memory._operations('{"op": "add"}') == []
    assert asyncio.iscoroutinefunction(memory.extract_memories)
