import assert from "node:assert/strict";
import { test } from "node:test";
import { llmCommand, ollamaInfo, readStream } from "./ollama.mjs";
import { dispatch } from "./protocol.mjs";

function sse(lines) {
  const text = lines.map((l) => `data: ${typeof l === "string" ? l : JSON.stringify(l)}\n`).join("");
  const mid = Math.floor(text.length / 2); // cut in the middle of a line, as the network does
  return [new TextEncoder().encode(text.slice(0, mid)), new TextEncoder().encode(text.slice(mid))];
}

test("ollamaInfo lists the models, or says it is not running", async () => {
  const running = await ollamaInfo(async () => ({
    ok: true,
    json: async () => ({ models: [{ name: "qwen3:8b", size: 5e9, details: { family: "qwen3" } }, { size: 1 }] }),
  }));
  assert.deepEqual(running, { running: true, installed: true, models: [{ name: "qwen3:8b", size: 5e9, family: "qwen3" }] });
  const off = await ollamaInfo(async () => { throw new Error("ECONNREFUSED"); }, async () => "/usr/bin/ollama");
  assert.deepEqual(off, { running: false, installed: true, models: [] });
  const none = await ollamaInfo(async () => ({ ok: false, status: 500 }), async () => null);
  assert.equal(none.installed, false);
});

test("readStream gives the text as it comes, then the tool calls and the tokens", async () => {
  const deltas = [];
  const { toolCalls, usage } = await readStream(
    sse([
      { choices: [{ delta: { content: "Olá" } }] },
      { choices: [{ delta: { tool_calls: [{ index: 0, id: "a", function: { name: "weather", arguments: '{"city":' } }] } }] },
      { choices: [{ delta: { tool_calls: [{ index: 0, function: { arguments: '"Luanda"}' } }] } }] },
      { choices: [{ delta: { tool_calls: [{ index: 1, function: { name: "calculator", arguments: { expression: "1+1" } } }] } }] },
      { choices: [{ delta: { tool_calls: [{ index: 2, function: { name: "x", arguments: "{bad" } }] } }] },
      "not json",
      { choices: [], usage: { prompt_tokens: 5, completion_tokens: 2, total_tokens: 7 } },
      "[DONE]",
    ]),
    (d) => deltas.push(d),
  );
  assert.deepEqual(deltas, ["Olá"]);
  assert.deepEqual(toolCalls, [
    { id: "a", name: "weather", args: { city: "Luanda" } },
    { id: "pc1", name: "calculator", args: { expression: "1+1" } },
    { id: "pc2", name: "x", args: { _invalid: "{bad" } },
  ]);
  assert.equal(usage.total_tokens, 7);
});

test("llmCommand: only 127.0.0.1, clear errors, the pieces as progress", async () => {
  let asked;
  const progress = [];
  const ok = await llmCommand(
    { model: "qwen3:8b", messages: [{ role: "user", content: "olá" }], tools: [{ type: "function", function: { name: "t" } }] },
    { onProgress: (ev) => progress.push(ev) },
    async (url, init) => ((asked = { url, body: JSON.parse(init.body) }), { ok: true, status: 200, body: sse([{ choices: [{ delta: { content: "Oi" } }] }]) }),
  );
  assert.equal(asked.url, "http://127.0.0.1:11434/v1/chat/completions");
  assert.equal(asked.body.model, "qwen3:8b");
  assert.equal(asked.body.tools.length, 1);
  assert.deepEqual(progress, [{ delta: "Oi" }]);
  assert.equal(ok.ok, true);

  assert.match((await llmCommand({ model: "a b" })).error, /inválido/);
  const missing = await llmCommand({ model: "x" }, {}, async () => ({ ok: false, status: 404 }));
  assert.match(missing.error, /ollama pull x/);
  const failed = await llmCommand({ model: "x" }, {}, async () => ({ ok: false, status: 500, text: async () => "boom" }));
  assert.match(failed.error, /500: boom/);
  const down = await llmCommand({ model: "x" }, {}, async () => { throw new Error("ECONNREFUSED"); });
  assert.match(down.error, /não está a correr/);
  const controller = new AbortController();
  controller.abort();
  const stopped = await llmCommand({ model: "x" }, { signal: controller.signal }, async () => { throw new Error("aborted"); });
  assert.equal(stopped.error, "parado");
});

test("the llm command sends its pieces as progress, not to the overlay", async () => {
  const sent = [];
  const shown = [];
  const deps = {
    running: new Map(),
    send: (m) => sent.push(m),
    overlay: { step: (ev) => shown.push(ev) },
    llm: async (args, opts) => (opts.onProgress({ delta: "Olá" }), { ok: true, tool_calls: [], usage: null }),
  };
  await dispatch({ id: "r1", cmd: "llm", args: { model: "m" } }, deps);
  assert.deepEqual(sent, [{ id: "r1", ev: { delta: "Olá" } }, { id: "r1", ok: true, tool_calls: [], usage: null }]);
  assert.deepEqual(shown, []);
});
