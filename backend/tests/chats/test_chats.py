from tests.conftest import signup, sse_events


async def test_conversation(settings, client, agent):
    auth = await signup(client)
    chat_id = (await client.post("/chats", headers=auth, json={})).json()["id"]

    r = await client.post(f"/chats/{chat_id}/messages", headers=auth, json={"content": "Olá"})
    assert r.headers["content-type"].startswith("text/event-stream")
    assert "no-transform" in r.headers["cache-control"]  # never gzipped by a proxy: it must flow
    got = sse_events(r.text)
    assert [e["text"] for e in got if e["type"] == "delta"] == ["Olá, ", "**Ana**."]
    done = got[-1]
    assert done["type"] == "done"
    assert done["title"] == "Saudação inicial"  # the model's title, quotes stripped
    assert done["message"]["content"] == "Olá, **Ana**."
    assert done["message"]["tokens"] == 42
    assert done["message"]["model"] == settings.chat_model

    # the model got the persona, who is asking, and the question
    first = agent["stream"][0]
    assert "Jarvis" in first["system"] and "Ana Silva" in first["system"]
    assert first["history"] == [{"role": "user", "text": "Olá"}]

    messages = (await client.get(f"/chats/{chat_id}/messages", headers=auth)).json()
    assert [(m["role"], m["content"]) for m in messages] == [
        ("user", "Olá"),
        ("assistant", "Olá, **Ana**."),
    ]
    assert messages[1]["sources"] == [{"title": "Exemplo", "url": "https://example.com"}]

    # the second question goes with the history; the title isn't redone
    await client.post(f"/chats/{chat_id}/messages", headers=auth, json={"content": "E agora?"})
    assert [m["role"] for m in agent["stream"][1]["history"]] == ["user", "model", "user"]
    assert len(agent["complete"]) == 1

    # rename, pin, list, delete
    r = await client.patch(
        f"/chats/{chat_id}", headers=auth, json={"title": "Outro", "pinned": True}
    )
    assert (r.json()["title"], r.json()["pinned"]) == ("Outro", True)
    assert [c["id"] for c in (await client.get("/chats", headers=auth)).json()] == [chat_id]
    assert (await client.delete(f"/chats/{chat_id}", headers=auth)).status_code == 204
    assert (await client.get(f"/chats/{chat_id}", headers=auth)).status_code == 404


async def test_long_conversation_is_summarised(settings, client, agent):
    auth = await signup(client)
    chat_id = (await client.post("/chats", headers=auth, json={})).json()["id"]
    for i in range(3):
        await client.post(
            f"/chats/{chat_id}/messages", headers=auth, json={"content": f"pergunta {i}"}
        )

    # 6 messages > fold_after 4: the oldest 4 went into the summary, 2 kept as they are
    await client.post(f"/chats/{chat_id}/messages", headers=auth, json={"content": "pergunta 3"})
    last = agent["stream"][-1]
    assert "Resumo dos factos" in last["system"]
    assert [h["text"] for h in last["history"]] == ["pergunta 2", "Olá, **Ana**.", "pergunta 3"]


async def test_chats_are_private(settings, client, agent):
    ana = await signup(client)
    rui = await signup(client, username="rui", email="rui@empresa.ao")
    chat_id = (await client.post("/chats", headers=ana, json={})).json()["id"]
    assert (await client.get(f"/chats/{chat_id}", headers=rui)).status_code == 404
    assert (await client.get(f"/chats/{chat_id}/messages", headers=rui)).status_code == 404
    r = await client.post(f"/chats/{chat_id}/messages", headers=rui, json={"content": "olá"})
    assert r.status_code == 404
    assert (await client.get("/chats", headers=rui)).json() == []


async def test_no_model_key(settings, client):
    auth = await signup(client)
    settings.gemini_api_key = None
    chat_id = (await client.post("/chats", headers=auth, json={})).json()["id"]
    r = await client.post(f"/chats/{chat_id}/messages", headers=auth, json={"content": "olá"})
    assert r.status_code == 501 and "GEMINI_API_KEY" in r.json()["detail"]


async def test_model_failure_reaches_the_user(settings, client, agent, monkeypatch):
    from src.agents import runtime

    async def broken(settings, model, system, history, info, tools=None):
        yield "Meia "
        raise RuntimeError("caiu a ligação")

    monkeypatch.setattr(runtime, "stream_answer", broken)
    auth = await signup(client)
    chat_id = (await client.post("/chats", headers=auth, json={})).json()["id"]
    r = await client.post(f"/chats/{chat_id}/messages", headers=auth, json={"content": "olá"})
    kinds = [e["type"] for e in sse_events(r.text)]
    assert kinds == ["delta", "error", "done"]  # what was written is kept
    messages = (await client.get(f"/chats/{chat_id}/messages", headers=auth)).json()
    assert messages[-1]["content"] == "Meia "


async def test_models(settings, client):
    auth = await signup(client)
    models = (await client.get("/chats/models", headers=auth)).json()
    assert models[0] == {
        "id": "gemini-3.8-flash",
        "name": "Gemini 3.8 Flash",
        "description": "Com pesquisa na web",
        "available": True,
        "default": True,
    }
    assert [m["available"] for m in models] == [True, False, False]
    assert (await client.get("/chats/models")).status_code == 401

    settings.chat_model = "gemini-experimental"  # not in the list: shown first anyway
    models = (await client.get("/chats/models", headers=auth)).json()
    assert models[0]["id"] == "gemini-experimental" and models[0]["available"]


async def test_voice_turns_are_saved(settings, client, agent):
    auth = await signup(client)
    chat_id = (await client.post("/chats", headers=auth, json={})).json()["id"]

    r = await client.post(
        f"/chats/{chat_id}/voice",
        headers=auth,
        json={"user": "Que horas são?", "assistant": "São três."},
    )
    assert r.status_code == 201
    body = r.json()
    assert body["title"] == "Saudação inicial"  # the first turn names the conversation
    assert [(m["role"], m["voice"], m["model"]) for m in body["messages"]] == [
        ("user", True, None),
        ("assistant", True, settings.voice_model),
    ]

    # the assistant can speak unasked (empty user); typed messages carry on after
    await client.post(
        f"/chats/{chat_id}/voice",
        headers=auth,
        json={"user": "", "assistant": "Mais alguma coisa?"},
    )
    await client.post(f"/chats/{chat_id}/messages", headers=auth, json={"content": "Escrito"})
    messages = (await client.get(f"/chats/{chat_id}/messages", headers=auth)).json()
    assert [(m["role"], m["voice"]) for m in messages] == [
        ("user", True),
        ("assistant", True),
        ("assistant", True),
        ("user", False),
        ("assistant", False),
    ]
    # ...and the text model got the voice turns as history
    assert [h["text"] for h in agent["stream"][-1]["history"]][:2] == [
        "Que horas são?",
        "São três.",
    ]

    rui = await signup(client, username="rui", email="rui@empresa.ao")
    r = await client.post(
        f"/chats/{chat_id}/voice", headers=rui, json={"user": "x", "assistant": "y"}
    )
    assert r.status_code == 404
