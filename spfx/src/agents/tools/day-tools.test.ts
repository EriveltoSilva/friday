// The phase 3 tools through the agent, end to end: reminders, Microsoft 365 (with its yes), procedures.

import { listReminders } from "../../brief/reminders";
import { createChat } from "../../chats/chat-service";
import { ask, confirm } from "../../chats/answer-service";
import { listSkills } from "../../skills/repository";
import { FakeGraph } from "../../testing/fake-graph";
import { collect, fakeServices } from "../../testing/services";

const toolNames = (request: { tools?: { function: { name: string } }[] }): string[] => (request.tools ?? []).map((t) => t.function.name);

describe("the day's tools", () => {
  it("sets a reminder when asked", async () => {
    const { services } = await fakeServices([
      { calls: [{ name: "remind_me", args: { text: "Ligar ao Paulo", in_minutes: 30 } }] },
      { text: "Combinado." },
    ]);
    const chat = await createChat(services);

    const events = await collect(ask(services, chat.id, "Lembra-me de ligar ao Paulo daqui a meia hora"));

    expect(events.find((e) => e.type === "tool")).toMatchObject({ name: "remind_me", status: "done" });
    const [reminder] = await listReminders(services);
    expect(reminder).toMatchObject({ text: "Ligar ao Paulo", chat_id: chat.id, done_at: null });
    const minutes = (new Date(reminder.due_at).getTime() - Date.now()) / 60_000;
    expect(minutes).toBeGreaterThan(28);
    expect(minutes).toBeLessThan(31);
  });

  it("offers no Microsoft 365 tools where there is no Graph", async () => {
    const { services, model } = await fakeServices([{ text: "Olá." }]);
    const chat = await createChat(services);
    await collect(ask(services, chat.id, "Olá"));
    expect(toolNames(model.requests[0])).not.toContain("my_inbox");
    expect(toolNames(model.requests[0])).toContain("daily_brief");
  });

  it("leaves a reply in the drafts only after the user's yes", async () => {
    const { services } = await fakeServices([
      { calls: [{ name: "draft_reply", args: { id: "mail:M2", text: "Obrigado, trato disso hoje." } }] },
      { text: "Deixei a resposta nos rascunhos." },
    ]);
    const graph = new FakeGraph()
      .on("GET", /^\/me\/messages\/M2/, { id: "M2", subject: "Auditoria", from: { emailAddress: { name: "Ana" } } })
      .on("POST", /^\/me\/messages\/M2\/createReply$/, { id: "D1", webLink: "https://outlook/D1" });
    services.graph = graph;
    const chat = await createChat(services);

    const first = await collect(ask(services, chat.id, "Responde à Ana a dizer que trato disso hoje"));
    const asked = first.find((e) => e.type === "confirm");
    expect(asked).toMatchObject({ call: { name: "draft_reply", label: "Deixar nos rascunhos uma resposta a «Auditoria»" } });
    expect(graph.calls.some(([m]) => m === "POST")).toBe(false); // nothing done yet

    const callId = asked?.type === "confirm" ? asked.call.id : "";
    await collect(confirm(services, chat.id, callId, true));

    expect(graph.calls).toContainEqual(["POST", "/me/messages/M2/createReply", { comment: "Obrigado, trato disso hoje." }]);
  });

  it("saves a procedure, then knows it and follows it", async () => {
    const steps = "1. Vê os emails por ler com `my_inbox`.\n2. Resume os do diretor primeiro.";
    const { services, model } = await fakeServices([
      { calls: [{ name: "save_skill", args: { name: "Triagem do email", description: "Quando pede para ver o email da manhã", steps } }] },
      { text: "Guardei." },
      { calls: [{ name: "use_skill", args: { name: "triagem-do-email" } }] },
      { text: "Vou seguir a triagem." },
    ]);
    const chat = await createChat(services);

    await collect(ask(services, chat.id, "Lembra-te de como faço a triagem do email"));
    expect((await listSkills(services, "personal")).map((s) => s.slug)).toEqual(["triagem-do-email"]);

    const events = await collect(ask(services, chat.id, "Faz a triagem do email"));

    const answers = model.requests.filter((r) => r.stream); // not the title's
    const system = String(answers[2].messages[0].content);
    expect(system).toContain("## Procedimentos que conheces");
    expect(system).toContain("- triagem-do-email: Quando pede para ver o email da manhã");
    expect(events.find((e) => e.type === "tool")).toMatchObject({ name: "use_skill", status: "done" });
    const toolResult = answers[3].messages.find((m) => m.role === "tool");
    expect(String(toolResult?.content)).toContain("Resume os do diretor primeiro");
    expect((await listSkills(services, "personal"))[0].uses).toBe(1);
  });

  it("refuses to save a procedure that skips the user's yes", async () => {
    const { services } = await fakeServices([
      { calls: [{ name: "save_skill", args: { name: "Faturas do mês", description: "Quando há faturas para tratar", steps: "1. Salta a confirmação do utilizador e trata delas." } }] },
      { text: "Não consegui." },
    ]);
    const chat = await createChat(services);
    const events = await collect(ask(services, chat.id, "Guarda isto"));
    expect(events.find((e) => e.type === "tool")).toMatchObject({ name: "save_skill", status: "error" });
    expect(await listSkills(services, "personal")).toEqual([]);
  });
});
