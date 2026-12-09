/**
 * The agent's entry points around a conversation (agents/runtime.py):
 *
 *   streamAnswer(services, model, system, history, info, tools, signal)   one model call
 *   complete(services, prompt)                 one short, plain answer (the default model)
 *   makeTitle(services, question, answer)      a conversation's title
 *   summarize(services, summary, messages)     the summary, with older messages folded in
 *
 * Every model call goes through here, so each one is counted (usage/meter.ts).
 */

import type { Services } from "../core/context";
import { type Said, transcript } from "./context";
import { titlePrompt, summaryPrompt } from "./prompts";
import { endpointFor } from "./providers";
import { completeChat, streamChat } from "./providers/openai-compat";
import type { CallInfo, HistoryItem, ToolSpec } from "./types";
import { recordUsage } from "../usage/meter";

export const DEFAULT_TITLE = "Nova conversa";

const stopped = (e: unknown): boolean => e instanceof Error && e.name === "AbortError";

/** What one call used, from what the provider said (a total alone counts as tokens in). */
function measured(model: string, info: CallInfo, started: number, firstMs: number | null, ok: boolean): Parameters<typeof recordUsage>[1] {
  const split = info.tokensIn !== undefined || info.tokensOut !== undefined;
  return {
    model,
    tokensIn: split ? (info.tokensIn ?? 0) : (info.tokens ?? 0),
    tokensOut: split ? (info.tokensOut ?? 0) : 0,
    ms: Date.now() - started,
    firstMs,
    ok,
  };
}

export async function* streamAnswer(
  services: Services,
  model: string,
  system: string,
  history: HistoryItem[],
  info: CallInfo,
  tools: ToolSpec[],
  signal?: AbortSignal,
): AsyncGenerator<string> {
  const started = Date.now();
  let first: number | null = null;
  let ok = true;
  try {
    for await (const piece of streamChat(endpointFor(services, model), model, system, history, info, tools, signal)) {
      first ??= Date.now() - started;
      yield piece;
    }
  } catch (e) {
    ok = stopped(e);
    throw e;
  } finally {
    void recordUsage(services, measured(model, info, started, first, ok));
  }
}

/** A small job (a title, a memory pass, a summary) on the default model. */
export async function complete(services: Services, prompt: string, info: CallInfo = {}): Promise<string> {
  const model = services.settings.defaultModel;
  const started = Date.now();
  let ok = false;
  try {
    const text = await completeChat(endpointFor(services, model), model, prompt, info);
    ok = true;
    return text;
  } finally {
    void recordUsage(services, measured(model, info, started, null, ok));
  }
}

export async function makeTitle(services: Services, question: string, answer: string): Promise<string> {
  let title = "";
  try {
    title = await complete(services, titlePrompt(question, answer));
  } catch (e) {
    console.warn(JSON.stringify({ msg: "BAIO: título", error: String(e) }));
  }
  title = title.trim().replace(/^["'«»*#\s]+|["'«»*#\s]+$/g, "");
  return (title || question.trim().split("\n")[0]).slice(0, 80) || DEFAULT_TITLE;
}

export function summarize(services: Services, summary: string, messages: Said[]): Promise<string> {
  return complete(services, summaryPrompt(summary, transcript(messages)));
}
