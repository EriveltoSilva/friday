"""O7: the admin's Uso tab: by user, model, day and department, and the monthly budgets."""

import datetime as dt
import uuid

from src.agents.models import ModelUsage
from src.core.database import get_sessionmaker
from tests.conftest import make_admin, signup


async def _id(client, auth) -> uuid.UUID:
    return uuid.UUID((await client.get("/auth/me", headers=auth)).json()["id"])


async def test_usage_report(settings, client):
    ana = await signup(client)
    await make_admin()
    rui = await signup(client, "rui", "rui@empresa.ao")
    assert (await client.get("/admin/usage", headers=rui)).status_code == 403
    rui_id, ana_id = await _id(client, rui), await _id(client, ana)
    r = await client.patch(
        f"/admin/users/{rui_id}", headers=ana, json={"department": " DSI  Norte "}
    )
    assert r.json()["department"] == "DSI Norte"

    now = dt.datetime.now(dt.UTC)
    async with get_sessionmaker()() as db:
        db.add_all([
            ModelUsage(user_id=rui_id, model="deepseek-flash", tokens_in=1000, tokens_out=500,
                       first_ms=300, ms=1200, cost=4.5, at=now),
            ModelUsage(user_id=rui_id, model="gemini-3.8-flash", tokens_in=10, tokens_out=5,
                       ms=800, cost=0.5, ok=False, at=now),
            ModelUsage(user_id=ana_id, model="deepseek-flash", tokens_in=100, tokens_out=50,
                       ms=900, cost=0.2, at=now),
            ModelUsage(user_id=None, model="deepseek-flash", kind="small", ms=100, at=now),
            ModelUsage(user_id=ana_id, model="old", cost=9.0, at=now - dt.timedelta(days=60)),
        ])  # fmt: skip
        await db.commit()

    settings.usage_user_budget = 5.0
    settings.usage_department_budgets = {"DSI Norte": 6.0}
    try:
        report = (await client.get("/admin/usage?days=30", headers=ana)).json()
    finally:
        settings.usage_user_budget = 0
        settings.usage_department_budgets = {}
    assert report["total"]["calls"] == 4 and report["total"]["errors"] == 1
    assert report["total"]["cost"] == 5.2
    first = report["by_user"][0]
    assert first["key"] == str(rui_id) and first["department"] == "DSI Norte"
    assert (first["calls"], first["cost"]) == (2, 5.0)
    assert first["over"] == "over" and first["month_cost"] == 5.0 and first["budget"] == 5.0
    system = next(u for u in report["by_user"] if u["label"] == "Sistema")
    assert system["budget"] == 0 and system["over"] == ""
    assert [m["key"] for m in report["by_model"]][:2] == ["deepseek-flash", "gemini-3.8-flash"]
    flash = report["by_model"][0]
    assert flash["tokens_in"] == 1100 and flash["first_ms"] == 300
    assert len(report["by_day"]) == 1 and report["by_day"][0]["calls"] == 4
    depts = {d["label"]: d for d in report["by_department"]}
    assert depts["DSI Norte"]["over"] == "near"  # 5.0 of 6.0
    assert "Sem departamento" in depts
    assert any("DSI Norte: chegou a 80% do orçamento" in w for w in report["warnings"])
    assert any("passou o orçamento" in w for w in report["warnings"])
    assert (await client.get("/admin/usage?days=0", headers=ana)).status_code == 422
