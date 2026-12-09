/**
 * A model server in memory, for tests: answers /chat/completions as DeepSeek does (server-sent
 * events, tool calls in pieces, usage at the end), from a script of turns.
 *
 *   const model = new FakeModel([{ calls: [{ name: "calculator", args: { expression: "1+1" } }] }, { text: "Dá 2." }]);
 *   services.fetch = model.fetch;
 *   model.requests[0].messages   // what the agent sent
 */

export interface ScriptedTurn {
  text?: string;
  calls?: { name: string; args: Record<string, unknown> }[];
  status?: number; // an HTTP error instead of an answer
}

interface ChatRequest {
  model: string;
  messages: { role: string; content: string | null; tool_calls?: unknown[] }[];
  tools?: { function: { name: string } }[];
  stream?: boolean;
}

export class FakeModel {
  readonly requests: ChatRequest[] = [];
  /** Answers to the small jobs (titles, memory, summaries), in order; then "Título". */
  readonly small: string[] = [];

  constructor(private readonly turns: ScriptedTurn[]) {}

  /** Other addresses (the weather, the holidays): the first key the URL contains answers with its JSON. */
  readonly web: Record<string, unknown> = {};

  readonly fetch = async (url: RequestInfo | URL, init?: RequestInit): Promise<Response> => {
    const address = String(url);
    if (!address.includes("/chat/completions")) {
      const key = Object.keys(this.web).find((k) => address.includes(k));
      return key ? Response.json(this.web[key]) : new Response("não há", { status: 404 });
    }
    const body = JSON.parse(String(init?.body)) as ChatRequest;
    this.requests.push(body);
    if (!body.stream) return Response.json({ choices: [{ message: { content: this.small.shift() ?? "Título" } }] });
    const turn = this.turns.shift() ?? { text: "(sem mais respostas no guião)" };
    if (turn.status) return new Response(`{"error":"falhou"}`, { status: turn.status });
    return new Response(sse(turn), { headers: { "Content-Type": "text/event-stream" } });
  };
}

function sse(turn: ScriptedTurn): string {
  const chunks: unknown[] = [];
  // the text in small pieces, as a real model streams it
  for (const piece of (turn.text ?? "").match(/.{1,7}/gs) ?? []) chunks.push({ choices: [{ delta: { content: piece } }] });
  (turn.calls ?? []).forEach((c, index) => {
    const args = JSON.stringify(c.args);
    const half = Math.floor(args.length / 2);
    chunks.push({ choices: [{ delta: { tool_calls: [{ index, id: `call_${index}`, function: { name: c.name, arguments: args.slice(0, half) } }] } }] });
    chunks.push({ choices: [{ delta: { tool_calls: [{ index, function: { arguments: args.slice(half) } }] } }] });
  });
  chunks.push({ choices: [], usage: { prompt_tokens: 100, completion_tokens: 20, total_tokens: 120 } });
  return chunks.map((c) => `data: ${JSON.stringify(c)}\n\n`).join("") + "data: [DONE]\n\n";
}
