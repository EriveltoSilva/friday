/**
 * The local model of this PC: the Ollama the user installed (only the desktop app offers it).
 *
 *   ollamaInfo()            is it running, and which models it has (Definições shows them)
 *   llmCommand(args, opts)  the server's "llm" request: sent to Ollama's OpenAI-compatible
 *                           endpoint on 127.0.0.1, the text sent back as it comes
 *                           (opts.onProgress({delta})), then the tool calls and the tokens
 *
 * Only 127.0.0.1: the conversation never leaves this PC for a model in the cloud.
 */

import { which } from "./engine.mjs";

export const OLLAMA = "http://127.0.0.1:11434";
const NAME = /^[\w.:/-]{1,80}$/;

/** {running, installed, models: [{name, size, family}]} */
export async function ollamaInfo(fetchImpl = fetch, find = which) {
  try {
    const res = await fetchImpl(`${OLLAMA}/api/tags`, { signal: AbortSignal.timeout(3000) });
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const body = await res.json();
    const models = (body.models ?? []).map((m) => ({
      name: String(m.name ?? m.model ?? ""),
      size: Number(m.size ?? 0),
      family: String(m.details?.family ?? ""),
    }));
    return { running: true, installed: true, models: models.filter((m) => m.name) };
  } catch {
    return { running: false, installed: Boolean(await find("ollama")), models: [] };
  }
}

/** Read an OpenAI-style SSE stream: text out as it comes, tool calls and usage at the end. */
export async function readStream(body, onDelta) {
  const pending = new Map();
  let usage = null;
  let buffer = "";
  const decoder = new TextDecoder();
  const take = (line) => {
    if (!line.startsWith("data: ") || line === "data: [DONE]") return;
    let chunk;
    try {
      chunk = JSON.parse(line.slice(6));
    } catch {
      return;
    }
    if (chunk.usage) usage = chunk.usage;
    for (const choice of chunk.choices ?? []) {
      const delta = choice.delta ?? {};
      if (delta.content) onDelta(delta.content);
      for (const tc of delta.tool_calls ?? []) {
        const call = pending.get(tc.index ?? 0) ?? { id: "", name: "", args: "" };
        call.id = tc.id || call.id;
        call.name += tc.function?.name ?? "";
        const a = tc.function?.arguments;
        call.args += typeof a === "string" ? a : a ? JSON.stringify(a) : "";
        pending.set(tc.index ?? 0, call);
      }
    }
  };
  for await (const part of body) {
    buffer += typeof part === "string" ? part : decoder.decode(part, { stream: true });
    const lines = buffer.split("\n");
    buffer = lines.pop() ?? "";
    lines.forEach((l) => take(l.trim()));
  }
  take(buffer.trim());
  const toolCalls = [...pending.entries()]
    .sort(([a], [b]) => a - b)
    .map(([, c], i) => {
      let args;
      try {
        args = JSON.parse(c.args || "{}");
      } catch {
        args = { _invalid: c.args };
      }
      return { id: c.id || `pc${i}`, name: c.name, args };
    });
  return { toolCalls, usage };
}

export async function llmCommand(args, opts = {}, fetchImpl = fetch) {
  const model = String(args.model ?? "");
  if (!NAME.test(model)) return { ok: false, error: "nome de modelo inválido" };
  const body = { model, messages: args.messages ?? [], stream: true, stream_options: { include_usage: true } };
  if (Array.isArray(args.tools) && args.tools.length) body.tools = args.tools;
  let res;
  try {
    res = await fetchImpl(`${OLLAMA}/v1/chat/completions`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
      signal: opts.signal,
    });
  } catch (e) {
    if (opts.signal?.aborted) return { ok: false, error: "parado" };
    return { ok: false, error: `o Ollama não está a correr neste PC (${e instanceof Error ? e.message : e})` };
  }
  if (res.status === 404) return { ok: false, error: `o modelo ${model} não está no Ollama: ollama pull ${model}` };
  if (!res.ok) return { ok: false, error: `o Ollama respondeu ${res.status}: ${(await res.text()).slice(0, 200)}` };
  const { toolCalls, usage } = await readStream(res.body, (delta) => opts.onProgress?.({ delta }));
  return { ok: true, done: [], tool_calls: toolCalls, usage };
}
