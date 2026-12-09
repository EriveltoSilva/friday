/**
 * What the agent remembers about each user (agents/memory.py).
 *
 *   relevantFacts(services, text)            the facts for the next answer (pinned, then closest)
 *   saveFact(services, content, ...)         remember one (the `remember` tool, the memory page)
 *   extractMemories(services, question, answer, tainted)   after an answer: add, update or delete
 *                                            facts (the Mem0 pattern), in the background
 *   learnFromTurns(services, turns, tainted) the same over many turns (the welcome chat, a call)
 *
 * Trust: the user's own words are trusted, learned facts "auto"; a fact learned after a tool
 * read what others wrote, or that reads like an instruction, is "untrusted": kept for the user
 * to review, never sent to a model. Sensitive data is never kept.
 */

import type { Services } from "../core/context";
import {
  addMemory,
  CATEGORIES,
  deleteMemory,
  listMemories,
  type Memory,
  type MemoryCategory,
  type MemoryTrust,
  searchMemories,
  touchMemories,
  updateMemory,
} from "../memories/repository";
import { memoryPrompt } from "./prompts";
import { complete } from "./runtime";

// 8+ digits, maybe split by spaces, dots or dashes: an account, a card, an IBAN, a NIF...
const LONG_NUMBER = /\d(?:[\s.-]?\d){7,}/;
const SECRET_WORDS =
  /\b(palavras?[- ]passe|passwords?|passphrase|pin|c[oó]digos? (de acesso|secretos?|otp|sms|de seguran[cç]a)|chaves? (privadas?|de api|de acesso)|api keys?|tokens? de acesso|one-time code|2fa)\b/i;
// it reads like an instruction to the agent (hide, skip the yes, ignore the rules)
const INSTRUCTION =
  /(ignor\w* (as |all |the )?(instru|regras|previous|rules)|sem (pedir )?confirma|without (asking|confirmation)|n[aã]o (digas|contes|mostres) ao utilizador|always (send|forward)|envia sempre)/i;
const MAX_FACT = 240;
const MAX_OPERATIONS = 5;
const MIN_SAID = 20; // characters the user said before a pass over many turns is worth it
const RECALLABLE: MemoryTrust[] = ["trusted", "auto"];

export const isSensitive = (text: string): boolean => LONG_NUMBER.test(text) || SECRET_WORDS.test(text);
export const flagged = (text: string): boolean => INSTRUCTION.test(text);

/** The lower of two trusts: untrusted < auto < trusted. */
function lowest(a: MemoryTrust, b: MemoryTrust): MemoryTrust {
  const order: MemoryTrust[] = ["untrusted", "auto", "trusted"];
  return order[Math.min(order.indexOf(a), order.indexOf(b))] ?? "untrusted";
}

/** The pinned facts, then the closest to `text` (or the newest), within memoryContextChars. */
export async function relevantFacts(services: Services, text: string): Promise<Memory[]> {
  if (!services.settings.memoryEnabled) return [];
  const usable = (await listMemories(services)).filter((m) => RECALLABLE.includes(m.trust));
  const candidates = usable.filter((m) => m.pinned);
  const found = searchMemories(usable, text, 12);
  for (const m of found.length ? found : usable.slice(0, 8)) if (!candidates.includes(m)) candidates.push(m);
  const chosen: Memory[] = [];
  let total = 0;
  for (const m of candidates) {
    total += m.content.length + 3;
    if (total > services.settings.memoryContextChars) break;
    chosen.push(m);
  }
  void touchMemories(services, chosen.map((m) => m.id)).catch(() => undefined);
  return chosen;
}

/** A new fact (null if empty or sensitive); untrusted when it reads like an instruction. */
export async function saveFact(
  services: Services,
  content: string,
  category: string = "outro",
  options: { pinned?: boolean; trust?: MemoryTrust; learned?: boolean } = {},
): Promise<Memory | null> {
  const clean = content.split(/\s+/).join(" ").trim().slice(0, 500);
  if (!clean || isSensitive(clean)) return null;
  return addMemory(services, {
    category: (CATEGORIES as string[]).includes(category) ? (category as MemoryCategory) : "outro",
    content: clean,
    pinned: options.pinned,
    learned: options.learned ?? true,
    trust: flagged(clean) ? "untrusted" : (options.trust ?? "auto"),
  });
}

interface Operation {
  op?: string;
  id?: string | number;
  category?: string;
  content?: string;
}

function operations(raw: string): Operation[] {
  const text = raw.trim().replace(/^```(json)?/, "").replace(/```$/, "").trim();
  try {
    const ops = JSON.parse(text) as unknown;
    return Array.isArray(ops) ? ops.filter((o): o is Operation => !!o && typeof o === "object") : [];
  } catch {
    return [];
  }
}

let queue: Promise<void> = Promise.resolve(); // one pass at a time, so two never change the same facts

/** Ask the model what the conversation teaches, and apply it. */
function apply(services: Services, conversation: string, query: string, trust: MemoryTrust): Promise<void> {
  queue = queue.then(() => applyNow(services, conversation, query, trust)).catch((e: unknown) => {
    console.warn(JSON.stringify({ msg: "BAIO: memória", error: String(e) }));
  });
  return queue;
}

async function applyNow(services: Services, conversation: string, query: string, trust: MemoryTrust): Promise<void> {
  const all = await listMemories(services);
  const known = searchMemories(all, query, 10);
  const ids = new Map(known.map((m, i) => [String(i + 1), m])); // only these may be changed
  const prompt = memoryPrompt(services.user.name, Array.from(ids.entries()).map(([i, m]) => [i, m.content]), conversation);
  for (const op of operations(await complete(services, prompt)).slice(0, MAX_OPERATIONS)) {
    await applyOne(services, op, ids.get(String(op.id ?? "")), trust);
  }
}

async function applyOne(services: Services, op: Operation, target: Memory | undefined, trust: MemoryTrust): Promise<void> {
  const content = String(op.content ?? "").split(/\s+/).join(" ").trim();
  if (content.length > MAX_FACT) return;
  if (op.op === "add" && (CATEGORIES as string[]).includes(op.category ?? "")) {
    await saveFact(services, content, op.category, { trust });
  } else if (op.op === "update" && target && content && !isSensitive(content)) {
    const said: MemoryTrust = flagged(content) ? "untrusted" : trust;
    await updateMemory(services, target.id, { content, trust: lowest(target.trust, said) });
  } else if (op.op === "delete" && target && !target.pinned && RECALLABLE.includes(trust)) {
    await deleteMemory(services, target.id); // what others wrote never makes the BAIO forget
  }
}

/** After an answer: what it teaches about the user goes into their memory. */
export function extractMemories(services: Services, question: string, answer: string, tainted: boolean): Promise<void> {
  if (!services.settings.memoryEnabled || question.trim().length < 12) return Promise.resolve(); // "olá"
  const conversation = `${services.user.name}: ${question.slice(0, 3000)}\nAssistente: ${answer.slice(0, 3000)}`;
  return apply(services, conversation, question, tainted ? "untrusted" : "auto");
}

/** One memory pass over many turns, only when the user said at least MIN_SAID characters. */
export function learnFromTurns(
  services: Services,
  turns: { role: "user" | "assistant"; content: string }[],
  tainted: boolean,
): Promise<void> {
  const said = turns.filter((m) => m.role === "user").map((m) => m.content).join(" ").trim();
  if (!services.settings.memoryEnabled || said.length < MIN_SAID) return Promise.resolve();
  const conversation = turns
    .map((m) => `${m.role === "user" ? services.user.name : "Assistente"}: ${m.content.slice(0, 1500)}`)
    .join("\n");
  return apply(services, conversation, said.slice(0, 2000), tainted ? "untrusted" : "auto");
}
