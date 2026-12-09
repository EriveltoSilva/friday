// End to end: a question, the agent with its tools, the answer saved in the lists — over a
// fake SharePoint and a scripted model.

import { createChat, getChat, listMessages } from "./chat-service";
import { ask, confirm, retry } from "./answer-service";
import { cancelRun } from "../agents/runs";
import { addMemory, listMemories } from "../memories/repository";
import { collect, fakeServices } from "../testing/services";
import type { AnswerEvent } from "../api/types";

const deltas = (events: AnswerEvent[]): string =>
  events.map((e) => (e.type === "delta" ? e.text : "")).join("");

describe("ask", () => {
  it("streams the answer, saves both messages and titles the chat from the first question", async () => {
    const { services, model } = await fakeServices([{ text: "Bom dia! Em que posso ajudar?" }]);
    model.small.push("Saudação matinal");
    const chat = await createChat(services);

    const events = await collect(ask(services, chat.id, "Bom dia"));

    expect(deltas(events)).toBe("Bom dia! Em que posso ajudar?");
    const done = events.find((e) => e.type === "done");
    expect(done).toMatchObject({ title: "Saudação matinal", message: { role: "assistant", content: "Bom dia! Em que posso ajudar?" } });
    const saved = await listMessages(services, chat.id);
    expect(saved.map((m) => [m.role, m.content])).toEqual([
      ["user", "Bom dia"],
      ["assistant", "Bom dia! Em que posso ajudar?"],
    ]);
    expect((await getChat(services, chat.id)).title).toBe("Saudação matinal");
  });

  it("runs a tool and gives its result back to the model", async () => {
    const { services, model } = await fakeServices([
      { calls: [{ name: "calculator", args: { expression: "round(pmt(0.12/12, 60, 5000000), 2)" } }] },
      { text: "A prestação é 111 222,24." },
    ]);
    const chat = await createChat(services);

    const events = await collect(ask(services, chat.id, "Qual a prestação de 5 milhões a 60 meses a 12%?"));

    expect(events.find((e) => e.type === "tool")).toMatchObject({ name: "calculator", status: "done" });
    const toolMessage = model.requests[1].messages.find((m) => m.role === "tool");
    expect(JSON.parse(String(toolMessage?.content))).toMatchObject({ result: "111222.24" });
    const [, answer] = await listMessages(services, chat.id);
    expect(answer.tool_calls).toEqual([expect.objectContaining({ name: "calculator", status: "done" })]);
  });

  it("tells the model who is asking and what it knows about them", async () => {
    const { services, model } = await fakeServices([{ text: "Claro." }], { memoryEnabled: true });
    await addMemory(services, { category: "funcao", content: "Trabalha na Direção de Sistemas de Informação", trust: "trusted" });
    model.small.push("Título", "[]"); // the title, then the memory pass: nothing new
    const chat = await createChat(services);

    await collect(ask(services, chat.id, "O que faço na direção de sistemas?"));

    const system = String(model.requests[0].messages[0].content);
    expect(system).toContain("Estás a falar com Maria João Silva");
    expect(system).toContain("Trabalha na Direção de Sistemas de Informação");
  });

  it("marks a spoken question and its answer, and asks for an answer to be heard", async () => {
    const { services, model } = await fakeServices([{ text: "São três e meia." }]);
    model.small.push("Hora");
    const chat = await createChat(services);

    await collect(ask(services, chat.id, "que horas são", { voice: true }));

    expect(String(model.requests[0].messages[0].content)).toContain("a resposta vai ser lida em voz alta");
    const saved = await listMessages(services, chat.id);
    expect(saved.map((m) => m.voice)).toEqual([true, true]);
  });

  it("explains a refused key in one short line", async () => {
    const { services } = await fakeServices([{ status: 401 }]);
    const chat = await createChat(services);

    const events = await collect(ask(services, chat.id, "Olá"));

    expect(events).toContainEqual({ type: "error", detail: "A chave do modelo foi recusada. Avisa o administrador.", code: "E10" });
  });
});

describe("confirmations", () => {
  it("waits for the user's yes before forgetting, and survives a reload", async () => {
    const { services, site } = await fakeServices([
      { calls: [{ name: "forget", args: { fact: "cafe" } }] },
      { text: "Pronto, esqueci." },
    ]);
    await addMemory(services, { category: "preferencia", content: "Gosta de café sem açúcar" });
    const chat = await createChat(services);

    const first = await collect(ask(services, chat.id, "Esquece que gosto de café"));
    const asked = first.find((e) => e.type === "confirm");
    expect(asked).toMatchObject({ call: { name: "forget", label: "Esquecer: «Gosta de café sem açúcar»" } });
    expect(await listMemories(services)).toHaveLength(1); // nothing done yet
    const reloaded = await getChat(services, chat.id); // the page was left and opened again
    expect(reloaded.pending).toMatchObject({ name: "forget" });

    const callId = asked?.type === "confirm" ? asked.call.id : "";
    const second = await collect(confirm(services, chat.id, callId, true));

    expect(second.find((e) => e.type === "tool")).toMatchObject({ name: "forget", status: "done" });
    expect(deltas(second)).toBe("Pronto, esqueci.");
    expect(await listMemories(services)).toHaveLength(0);
    expect(site.items("BaioRuns").map((r) => r.Status)).toEqual(["done"]);
  });

  it("a new question closes a confirmation left open, saying it was not done", async () => {
    const { services } = await fakeServices([{ calls: [{ name: "forget", args: { fact: "cafe" } }] }, { text: "Olá de novo." }]);
    await addMemory(services, { category: "preferencia", content: "Gosta de café" });
    const chat = await createChat(services);
    await collect(ask(services, chat.id, "Esquece o café"));

    await collect(ask(services, chat.id, "Afinal não, deixa estar"));

    const messages = await listMessages(services, chat.id);
    expect(messages[1].content).toContain("_Não fiz: Esquecer: «Gosta de café» (ficou sem confirmação)._");
    expect(await listMemories(services)).toHaveLength(1);
  });
});

describe("retry and stop", () => {
  it("answers the last question again in place of the last answer", async () => {
    const { services } = await fakeServices([{ text: "Primeira." }, { text: "Segunda." }]);
    const chat = await createChat(services);
    await collect(ask(services, chat.id, "Diz uma palavra"));

    await collect(retry(services, chat.id));

    expect((await listMessages(services, chat.id)).map((m) => m.content)).toEqual(["Diz uma palavra", "Segunda."]);
  });

  it("stops when asked and keeps what was written", async () => {
    const { services } = await fakeServices([{ text: "Uma resposta bastante longa que vai ser interrompida." }]);
    const chat = await createChat(services);
    const events: AnswerEvent[] = [];
    for await (const e of ask(services, chat.id, "Fala")) {
      events.push(e);
      if (e.type === "delta") cancelRun(chat.id);
    }
    expect(events).toContainEqual({ type: "error", detail: "Interrompido.", code: "E33" });
    const [, kept] = await listMessages(services, chat.id);
    expect(kept.content.length).toBeGreaterThan(0);
  });
});
