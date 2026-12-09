/**
 * The OpenAI chat API shape, over fetch: DeepSeek now, MS Foundry (Azure AI) later, and any
 * OpenAI-compatible server. The backend's providers/openai_compat.py.
 *
 *   toMessages(system, history)                          our neutral history in this shape
 *   streamChat(endpoint, model, system, history, info, tools, signal)   the answer, in pieces
 *   completeChat(endpoint, model, prompt, info)          one short answer
 *   TextCalls                                            tool calls a model writes as text
 */

import type { CallInfo, HistoryItem, ToolCallRequest, ToolSpec } from "../types";

/** Where and how to call a model: the URL, and the headers that authenticate (a key or a token). */
export interface Endpoint {
  url: string;
  headers: () => Promise<Record<string, string>>;
  fetch: typeof fetch;
}

/** An HTTP error from the model's server: errors.ts reads its status. */
export class ProviderError extends Error {
  constructor(
    readonly status: number,
    message: string,
  ) {
    super(message);
    this.name = "ProviderError";
  }
}

const TAGGED = /<tool_call>\s*(\{[\s\S]*?\})\s*<\/tool_call>/g;
const FENCED = /```(?:json)?\s*(\{[\s\S]*?\})\s*```/g;
const OPENERS = ["<tool_call>", "```"];

type OpenAiMessage = Record<string, unknown>;

/** Our neutral history (types.ts) in the OpenAI shape. */
export function toMessages(system: string, history: HistoryItem[]): OpenAiMessage[] {
  const out: OpenAiMessage[] = [{ role: "system", content: system }];
  for (const m of history) {
    if (m.role === "tool") {
      out.push({ role: "tool", tool_call_id: m.id, content: JSON.stringify(m.result) });
    } else if (m.role === "model" && m.tool_calls?.length) {
      out.push(assistantWithCalls(m.text, m.tool_calls, m.reasoning));
    } else {
      out.push({ role: m.role === "user" ? "user" : "assistant", content: m.text });
    }
  }
  return out;
}

function assistantWithCalls(text: string, calls: ToolCallRequest[], reasoning?: string): OpenAiMessage {
  const msg: OpenAiMessage = {
    role: "assistant",
    content: text || null,
    tool_calls: calls.map((c) => ({
      id: c.id,
      type: "function",
      function: { name: c.name, arguments: JSON.stringify(c.args) },
    })),
  };
  // thinking + tools: the reasoning goes back in the same turn (DeepSeek asks for it)
  if (reasoning) msg.reasoning_content = reasoning;
  return msg;
}

interface Usage {
  total_tokens?: number;
  prompt_tokens?: number;
  completion_tokens?: number;
}

/** The tokens of a call, in `info`: total, in (the prompt) and out (the answer). */
export function readUsage(info: CallInfo, used: Usage | null | undefined): void {
  if (!used) return;
  info.tokensIn = used.prompt_tokens ?? 0;
  info.tokensOut = used.completion_tokens ?? 0;
  info.tokens = used.total_tokens ?? info.tokensIn + info.tokensOut;
}

/**
 * Tool calls written in the text (small models do it): what may be shown goes out at once;
 * from the first sign of a call (or the start of one, cut between pieces) it waits for the end.
 */
export class TextCalls {
  private held = "";

  constructor(private readonly names: ReadonlySet<string>) {}

  push(piece: string): string {
    if (!this.names.size) return piece;
    const text = this.held + piece;
    const cut = firstOpener(text) ?? partialOpenerAt(text);
    this.held = text.slice(cut);
    return text.slice(0, cut);
  }

  /** [what is left to show, the calls read from what was held]. */
  finish(): [string, ToolCallRequest[]] {
    const calls: ToolCallRequest[] = [];
    let rest = this.held;
    for (const pattern of [TAGGED, FENCED]) {
      for (const m of Array.from(rest.matchAll(pattern))) {
        const call = this.readCall(m[1], calls.length);
        if (!call) continue;
        calls.push(call);
        rest = rest.replace(m[0], "");
      }
    }
    this.held = "";
    return [rest, calls];
  }

  private readCall(raw: string, n: number): ToolCallRequest | null {
    let parsed: { name?: string; arguments?: unknown; parameters?: unknown };
    try {
      parsed = JSON.parse(raw);
    } catch {
      return null;
    }
    if (!parsed || typeof parsed.name !== "string" || !this.names.has(parsed.name)) return null;
    return { id: `text${n}`, name: parsed.name, args: parseArgs(parsed.arguments ?? parsed.parameters ?? {}) };
  }
}

function firstOpener(text: string): number | null {
  const starts = OPENERS.map((o) => text.indexOf(o)).filter((i) => i >= 0);
  return starts.length ? Math.min(...starts) : null;
}

/** Where the end of `text` may be the start of an opener (kept back), else its length. */
function partialOpenerAt(text: string): number {
  for (let n = Math.min(text.length, 11); n > 0; n--) {
    const tail = text.slice(-n);
    if (OPENERS.some((o) => o.startsWith(tail))) return text.length - n;
  }
  return text.length;
}

function parseArgs(raw: unknown): Record<string, unknown> {
  if (typeof raw !== "string") return (raw as Record<string, unknown>) ?? {};
  if (!raw.trim()) return {};
  try {
    return JSON.parse(raw) as Record<string, unknown>;
  } catch {
    return { _invalid: raw };
  }
}

interface ChunkDelta {
  content?: string;
  reasoning_content?: string;
  tool_calls?: { index?: number; id?: string; function?: { name?: string; arguments?: string } }[];
}

interface Chunk {
  usage?: Usage;
  choices?: { delta?: ChunkDelta }[];
}

/** One model call, streamed: yields the text; `info` gets the tokens, tool calls and reasoning. */
export async function* streamChat(
  endpoint: Endpoint,
  model: string,
  system: string,
  history: HistoryItem[],
  info: CallInfo,
  tools: ToolSpec[],
  signal?: AbortSignal,
): AsyncGenerator<string> {
  const body: Record<string, unknown> = {
    model,
    messages: toMessages(system, history),
    stream: true,
    stream_options: { include_usage: true },
  };
  if (tools.length) body.tools = tools.map((t) => ({ type: "function", function: t }));
  const res = await post(endpoint, body, signal);
  const pending = new Map<number, { id: string; name: string; args: string }>();
  const written = new TextCalls(new Set(tools.map((t) => t.name)));
  let reasoning = "";
  for await (const chunk of sseChunks(res)) {
    readUsage(info, chunk.usage);
    for (const choice of chunk.choices ?? []) {
      const delta = choice.delta ?? {};
      reasoning += delta.reasoning_content ?? "";
      collectCalls(pending, delta);
      const text = written.push(delta.content ?? "");
      if (text) yield text;
    }
  }
  const [rest, inText] = written.finish();
  if (rest.trim() && !inText.length) yield rest;
  const calls = assembledCalls(pending);
  info.toolCalls = calls.length ? calls : inText;
  if (reasoning) info.reasoning = reasoning;
}

function collectCalls(pending: Map<number, { id: string; name: string; args: string }>, delta: ChunkDelta): void {
  for (const tc of delta.tool_calls ?? []) {
    const index = tc.index ?? 0;
    const call = pending.get(index) ?? { id: "", name: "", args: "" };
    call.id = tc.id || call.id;
    call.name += tc.function?.name ?? "";
    call.args += tc.function?.arguments ?? "";
    pending.set(index, call);
  }
}

function assembledCalls(pending: Map<number, { id: string; name: string; args: string }>): ToolCallRequest[] {
  return Array.from(pending.entries())
    .sort(([a], [b]) => a - b)
    .map(([, c], i) => ({ id: c.id || `call${i}`, name: c.name, args: parseArgs(c.args || "{}") }));
}

/** The server-sent events of a streamed answer, as parsed chunks. */
async function* sseChunks(res: Response): AsyncGenerator<Chunk> {
  if (!res.body) return;
  const reader = res.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += value;
    const lines = buffer.split("\n");
    buffer = lines.pop() ?? "";
    for (const line of lines) {
      const data = line.trim();
      if (!data.startsWith("data: ") || data === "data: [DONE]") continue;
      yield JSON.parse(data.slice(6)) as Chunk;
    }
  }
}

async function post(endpoint: Endpoint, body: unknown, signal?: AbortSignal): Promise<Response> {
  const res = await endpoint.fetch(`${endpoint.url.replace(/\/$/, "")}/chat/completions`, {
    method: "POST",
    headers: { "Content-Type": "application/json", ...(await endpoint.headers()) },
    body: JSON.stringify(body),
    signal,
  });
  if (!res.ok) throw new ProviderError(res.status, `${res.status} ${await res.text().catch(() => "")}`.slice(0, 500));
  return res;
}

/** One short, plain answer (titles, summaries, the memory pass). */
export async function completeChat(endpoint: Endpoint, model: string, prompt: string, info?: CallInfo): Promise<string> {
  const res = await post(endpoint, { model, messages: [{ role: "user", content: prompt }], stream: false });
  const data = (await res.json()) as { usage?: Usage; choices?: { message?: { content?: string } }[] };
  if (info) readUsage(info, data.usage);
  return (data.choices?.[0]?.message?.content ?? "").trim();
}
