from tests.conftest import signup


async def test_projects(settings, client, agent):
    auth = await signup(client)
    r = await client.post(
        "/projects",
        headers=auth,
        json={"name": " Risco ", "instructions": "Responde sempre com a norma aplicável."},
    )
    assert r.status_code == 201
    project = r.json()
    assert project["name"] == "Risco"

    # a conversation in the project follows its instructions
    chat = (await client.post("/chats", headers=auth, json={"project_id": project["id"]})).json()
    assert chat["project_id"] == project["id"]
    await client.post(f"/chats/{chat['id']}/messages", headers=auth, json={"content": "Olá"})
    assert "Responde sempre com a norma aplicável." in agent["stream"][0]["system"]

    other = (await client.post("/chats", headers=auth, json={})).json()
    listed = (await client.get("/chats", headers=auth, params={"project_id": project["id"]})).json()
    assert [c["id"] for c in listed] == [chat["id"]]

    # move a conversation in and out
    r = await client.patch(
        f"/chats/{other['id']}", headers=auth, json={"project_id": project["id"]}
    )
    assert r.json()["project_id"] == project["id"]
    r = await client.patch(f"/chats/{other['id']}", headers=auth, json={"project_id": None})
    assert r.json()["project_id"] is None

    r = await client.patch(f"/projects/{project['id']}", headers=auth, json={"description": "DR"})
    assert (r.json()["name"], r.json()["description"]) == ("Risco", "DR")
    assert [p["id"] for p in (await client.get("/projects", headers=auth)).json()] == [
        project["id"]
    ]
    assert (await client.get(f"/projects/{project['id']}", headers=auth)).status_code == 200

    # deleting the project keeps its conversations
    assert (await client.delete(f"/projects/{project['id']}", headers=auth)).status_code == 204
    assert (await client.get(f"/projects/{project['id']}", headers=auth)).status_code == 404
    assert (await client.get(f"/chats/{chat['id']}", headers=auth)).json()["project_id"] is None


async def test_projects_are_private(settings, client):
    ana = await signup(client)
    rui = await signup(client, username="rui", email="rui@empresa.ao")
    project = (await client.post("/projects", headers=ana, json={"name": "P"})).json()
    assert (await client.get(f"/projects/{project['id']}", headers=rui)).status_code == 404
    # nobody can put a conversation in someone else's project
    r = await client.post("/chats", headers=rui, json={"project_id": project["id"]})
    assert r.status_code == 404
    chat = (await client.post("/chats", headers=rui, json={})).json()
    r = await client.patch(f"/chats/{chat['id']}", headers=rui, json={"project_id": project["id"]})
    assert r.status_code == 404


async def test_pin_and_latest_activity(settings, client, agent):
    auth = await signup(client)
    old = (await client.post("/projects", headers=auth, json={"name": "Antigo"})).json()
    new = (await client.post("/projects", headers=auth, json={"name": "Novo"})).json()
    assert (old["pinned"], old["last_activity"] == old["updated_at"]) == (False, True)
    assert [p["name"] for p in (await client.get("/projects", headers=auth)).json()] == [
        "Novo",
        "Antigo",
    ]

    # a conversation in the old project brings it to the top
    chat = (await client.post("/chats", headers=auth, json={"project_id": old["id"]})).json()
    await client.post(f"/chats/{chat['id']}/messages", headers=auth, json={"content": "Olá"})
    listed = (await client.get("/projects", headers=auth)).json()
    assert [p["name"] for p in listed] == ["Antigo", "Novo"]
    assert listed[0]["last_activity"] > listed[0]["updated_at"]
    got = (await client.get(f"/projects/{old['id']}", headers=auth)).json()
    assert got["last_activity"] == listed[0]["last_activity"]

    r = await client.patch(f"/projects/{new['id']}", headers=auth, json={"pinned": True})
    assert r.json()["pinned"] is True and r.json()["name"] == "Novo"
