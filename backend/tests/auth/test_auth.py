from sqlalchemy import text

from src.core import database
from tests.conftest import signup


async def test_accounts(settings, client):
    auth = await signup(client, username="Ana")
    assert (await client.get("/auth/me", headers=auth)).json()["username"] == "ana"
    assert (await client.get("/auth/me")).status_code == 401
    assert (
        await client.get("/auth/me", headers={"Authorization": "Bearer lixo"})
    ).status_code == 401

    # duplicates, by username and by email
    for username, email in [("ana", "x@empresa.ao"), ("ana2", "ANA@empresa.ao")]:
        r = await client.post(
            "/auth/signup",
            json={"username": username, "email": email, "full_name": "A", "password": "segredo123"},
        )
        assert r.status_code == 409

    # login by username or email; wrong password; unknown account
    for login in ["ana", "Ana@Empresa.ao"]:
        r = await client.post("/auth/token", json={"username": login, "password": "segredo123"})
        assert r.status_code == 200
    r = await client.post("/auth/token", json={"username": "ana", "password": "x"})
    assert r.status_code == 401
    r = await client.post("/auth/token", json={"username": "ninguem", "password": "x"})
    assert r.status_code == 401

    # change password
    r = await client.put(
        "/auth/me/password", headers=auth, json={"password": "x", "new_password": "novo12345"}
    )
    assert r.status_code == 400
    r = await client.put(
        "/auth/me/password",
        headers=auth,
        json={"password": "segredo123", "new_password": "novo12345"},
    )
    assert r.status_code == 204
    r = await client.post("/auth/token", json={"username": "ana", "password": "novo12345"})
    assert r.status_code == 200

    # a deactivated account: no login, and its token stops working
    async with database.get_sessionmaker()() as db:
        await db.execute(text("UPDATE tbl_users SET is_active = false"))
        await db.commit()
    r = await client.post("/auth/token", json={"username": "ana", "password": "novo12345"})
    assert r.status_code == 403
    assert (await client.get("/auth/me", headers=auth)).status_code == 401


async def test_signup_rules(settings, client):
    def body(username: str, email: str) -> dict:
        return {"username": username, "email": email, "full_name": "X", "password": "segredo123"}

    settings.signup_domains = ["empresa.ao"]
    assert (await client.post("/auth/signup", json=body("rui", "rui@gmail.com"))).status_code == 403
    await signup(client, username="rui", email="rui@empresa.ao")
    settings.allow_signup = False
    assert (
        await client.post("/auth/signup", json=body("eva", "eva@empresa.ao"))
    ).status_code == 403


async def test_errors_keep_fastapis_shape(settings, client):
    """The web app reads {"detail": "..."} (a string, or a list of field errors)."""
    r = await client.get("/auth/me")
    assert r.json() == {"detail": "sessão necessária"}
    r = await client.post("/auth/signup", json={"username": "x"})
    assert r.status_code == 422 and isinstance(r.json()["detail"], list)
