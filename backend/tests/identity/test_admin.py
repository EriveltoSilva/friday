"""/admin/*: users and the persona, administrators only."""

from tests.conftest import make_admin, signup


async def test_only_admins(settings, client):
    auth = await signup(client)
    assert (await client.get("/admin/users", headers=auth)).status_code == 403
    assert (await client.get("/admin/persona", headers=auth)).status_code == 403
    assert (await client.get("/admin/users")).status_code == 401


async def test_manage_users(settings, client):
    ana = await signup(client)
    await make_admin()
    rui = await signup(client, username="rui", email="rui@empresa.ao")
    users = (await client.get("/admin/users", headers=ana)).json()
    assert {u["username"]: u["role"] for u in users} == {"ana": "admin", "rui": "user"}
    ana_id = next(u["id"] for u in users if u["username"] == "ana")
    rui_id = next(u["id"] for u in users if u["username"] == "rui")

    r = await client.patch(f"/admin/users/{rui_id}", headers=ana, json={"role": "admin"})
    assert r.json()["role"] == "admin"
    r = await client.patch(f"/admin/users/{rui_id}", headers=ana, json={"is_active": False})
    assert r.json()["is_active"] is False
    assert (await client.get("/auth/me", headers=rui)).status_code in (401, 403)

    # nobody locks themselves out
    for body in ({"is_active": False}, {"role": "user"}):
        r = await client.patch(f"/admin/users/{ana_id}", headers=ana, json=body)
        assert r.status_code == 400
    missing = "00000000-0000-0000-0000-000000000000"
    assert (await client.patch(f"/admin/users/{missing}", headers=ana, json={})).status_code == 404


async def test_persona_versions(settings, client, agent):
    auth = await signup(client)
    await make_admin()
    versions = (await client.get("/admin/persona", headers=auth)).json()
    assert [(v["version"], v["active"]) for v in versions] == [(0, True)]  # the built-in

    body = {"content": "És o BAIO, assistente do banco. Responde sempre em português.",
            "rules": "Nunca divulgues dados de clientes."}  # fmt: skip
    first = (await client.put("/admin/persona", headers=auth, json=body)).json()
    assert (first["version"], first["active"]) == (1, True)
    second = (
        await client.put("/admin/persona", headers=auth, json={**body, "rules": "Regra dois."})
    ).json()
    assert second["version"] == 2

    # the agent uses the active version
    chat_id = (await client.post("/chats", headers=auth, json={})).json()["id"]
    await client.post(f"/chats/{chat_id}/messages", headers=auth, json={"content": "olá"})
    system = agent["stream"][-1]["system"]
    assert "És o BAIO" in system and "Regra dois." in system

    r = await client.post(f"/admin/persona/{first['id']}/activate", headers=auth)
    assert r.json()["active"] and r.json()["version"] == 1
    versions = (await client.get("/admin/persona", headers=auth)).json()
    assert [v["version"] for v in versions if v["active"]] == [1]

    r = await client.post("/admin/persona/built-in/activate", headers=auth)
    assert r.json()["version"] == 0
    versions = (await client.get("/admin/persona", headers=auth)).json()
    assert [v["version"] for v in versions if v["active"]] == [0]
    missing = "00000000-0000-0000-0000-000000000000"
    assert (
        await client.post(f"/admin/persona/{missing}/activate", headers=auth)
    ).status_code == 404
