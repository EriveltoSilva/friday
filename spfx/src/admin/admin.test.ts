// The administration over a fake SharePoint: people (role, active, limits), the persona with
// its versions, what the agent is told, and the audit of the runs.

import { createChat } from "../chats/chat-service";
import { ask } from "../chats/answer-service";
import { RUNS_LIST } from "../core/lists";
import { collect, fakeServices } from "../testing/services";
import { activatePersona, activePersona, listPersonas, savePersona } from "./persona";
import { auditCheck, changedAfterEnd, missingIds, qualityStats, runDetail } from "./quality";
import { listUsers, myPolicy, patchUser, setAdmin } from "./users";

const JOANA = { Title: "Joana Costa", Email: "joana.costa@banco.ao", LoginName: "i:0#.f|membership|joana.costa@banco.ao" };

describe("users", () => {
  it("lists the people of the site, makes one an administrator and back", async () => {
    const { services, site } = await fakeServices();
    site.people.set(9, JOANA);

    const before = await listUsers(services);
    expect(before.map((u) => [u.name, u.admin])).toEqual([
      ["Maria João Silva", true],
      ["Joana Costa", false],
    ]);
    await setAdmin(services, 9, true);
    expect(site.owners.has(9)).toBe(true);
    await setAdmin(services, 9, false);
    expect(site.owners.has(9)).toBe(false);
    await expect(setAdmin(services, site.userId, false)).rejects.toThrow("o teu próprio papel");
  });

  it("keeps active, department and limits, and refuses a turned-off user's question", async () => {
    const { services, site } = await fakeServices([{ text: "Olá" }]);
    site.people.set(9, JOANA);

    const saved = await patchUser(services, 9, { department: " DSI ", active: false, limits: { every: { per_minute: 2.7, per_hour: -1 }, tools: {} } });
    expect(saved).toMatchObject({ department: "DSI", active: false, limits: { every: { per_minute: 2, per_hour: 0 } } });

    await patchUser(services, site.userId, { limits: { every: null, tools: { calculator: { per_minute: 1, per_hour: 0 } } } });
    expect((await myPolicy(services)).limits.tools.calculator).toEqual({ per_minute: 1, per_hour: 0 });
    await expect(patchUser(services, site.userId, { active: false })).rejects.toThrow("a tua própria conta");

    const as = { ...services, user: { ...services.user, spId: 9, isAdmin: false } };
    await expect(collect(ask(as, "1", "Olá"))).rejects.toThrow("desativou o teu acesso");
  });

  it("refuses the administration to who isn't an owner", async () => {
    const { services } = await fakeServices();
    const user = { ...services, user: { ...services.user, isAdmin: false } };
    await expect(listUsers(user)).rejects.toThrow("só os administradores");
  });
});

describe("persona", () => {
  it("saves versions, activates one, and the agent is told the active one", async () => {
    const { services, model } = await fakeServices([{ text: "Certo." }]);

    expect((await listPersonas(services)).map((p) => [p.version, p.active])).toEqual([[0, true]]);
    await savePersona(services, "És o assistente do banco, sóbrio e breve em tudo.", "Nunca dês conselhos de investimento.");
    const second = await savePersona(services, "És o assistente do banco, caloroso e com exemplos.", "");
    await activatePersona(services, "1");
    expect((await listPersonas(services)).map((p) => [p.version, p.active])).toEqual([
      [2, false],
      [1, true],
      [0, false],
    ]);
    expect(second.version).toBe(2);
    expect((await activePersona(services)).rules).toBe("Nunca dês conselhos de investimento.");

    const chat = await createChat(services);
    await collect(ask(services, chat.id, "Olá"));
    const system = String(model.requests[0].messages[0].content);
    expect(system).toContain("sóbrio e breve");
    expect(system).toContain("## Regras da organização (cumpre sempre)\nNunca dês conselhos de investimento.");

    await expect(savePersona(services, "curta", "")).rejects.toThrow("curta demais");
  });
});

describe("quality and audit", () => {
  it("counts the runs and finds a run changed after it ended", async () => {
    const { services, site } = await fakeServices([
      { calls: [{ name: "calculator", args: { expression: "2+2" } }] },
      { text: "Dá 4." },
    ]);
    const chat = await createChat(services);
    await collect(ask(services, chat.id, "Quanto é 2+2?"));

    const stats = await qualityStats(services, 30, new Date("2026-12-10T00:00:00Z"));
    expect(stats.runs).toBe(1);
    expect(stats.models[0]).toMatchObject({ model: "deepseek-flash", runs: 1, ok: 1 });
    expect(stats.tools[0]).toMatchObject({ tool: "calculator", calls: 1, errors: 0 });

    const [run] = site.items(RUNS_LIST);
    expect(await auditCheck(services)).toMatchObject({ ok: true, checked: 1, deleted: 0 });
    expect((await runDetail(services, String(run.Id))).sealed).toBe(true);

    site.edit(RUNS_LIST, run.Id, { Rating: 1 }); // a rating is allowed
    expect((await auditCheck(services)).ok).toBe(true);
    site.edit(RUNS_LIST, run.Id, { Tokens: 1 }); // a change is not
    expect(await auditCheck(services)).toMatchObject({ ok: false, changed: [{ id: String(run.Id), fields: ["Tokens"] }] });
  });

  it("checks versions and ids on their own", () => {
    const ended = { Status: "done", Tokens: 10, Rating: null };
    expect(changedAfterEnd([{ Status: "running" }, ended, { ...ended, Rating: 1 }])).toEqual([]);
    expect(changedAfterEnd([{ Status: "running" }, ended, { ...ended, Status: "failed" }])).toEqual(["Status"]);
    expect(missingIds([5, 3, 4])).toBe(0);
    expect(missingIds([7, 3, 4])).toBe(2);
  });
});
