/**
 * The agent's answers in a conversation: ask, answer the last question again, confirm a tool
 * (chats/services/answer_services.py).
 *
 * Each answer is a run (agents/runs.ts: one at a time per conversation) driven by the loop
 * (agents/loop.ts). The events go to the screen as they come; the answer is saved when the run
 * ends, stopped or not. A run that stops to ask for a confirmation saves nothing yet: it waits
 * in BaioRuns until the user answers.
 *
 *   for await (const e of ask(services, chatId, "Quanto é 15% de 200?")) render(e);
 */

import { buildChatContext } from "../agents/context";
import { CANCELLED, errorEvent, explain } from "../agents/errors";
import { introNote, QUESTIONS, wantsSkip } from "../agents/intro";
import { resolvePending, runAgent } from "../agents/loop";
import { extractMemories, learnFromTurns, relevantFacts } from "../agents/memory";
import { resolveModel } from "../agents/providers";
import { closeWaiting, finishRun, pauseRun, resumeRun, type Run, type RunStatus, startRun, waitingRuns } from "../agents/runs";
import { DEFAULT_TITLE, makeTitle } from "../agents/runtime";
import { externalTools } from "../agents/tools";
import { type HistoryItem, newState, type RunState, type ToolContext } from "../agents/types";
import { VOICE_NOTE } from "../agents/voice";
import type { AnswerEvent, Message } from "../api/types";
import type { Services } from "../core/context";
import { badRequest, notFound } from "../core/errors";
import { getProject } from "../projects/repository";
import { foldOldMessages, ownChat } from "./chat-service";
import { MYDATA_TOOLS } from "../agents/tools/mydata";
import { activePersona } from "../admin/persona";
import { mustBeActive } from "../admin/users";
import type { UserLimits } from "../agents/rates";
import { getUserSettings } from "../identity/settings";
import { index as skillIndex } from "../skills/repository";
import * as repo from "./repository";

const RUN_STATUS: Record<RunState["status"], RunStatus> = {
  running: "done",
  waiting: "waiting",
  done: "done",
  limit: "limit",
  cancelled: "cancelled",
  failed: "failed",
};

/** What one answer needs besides its run: who, where, and what the model is told. */
interface AnswerPlan {
  chat: repo.ChatRecord;
  seq: number; // the place of the answer in the chat
  titleFrom: string | null; // the first question: the chat gets its title from it
  system: string;
  history: HistoryItem[];
  intro: { answers: number; over: boolean };
  voice: boolean; // the question was spoken: the answer is read out loud
  limits: UserLimits; // how often this user may run each tool
  hidden: Set<string>; // tools the user can't have here (Microsoft 365 off or not approved)
}

/** How a question came: typed (the default) or spoken in a voice conversation. */
export interface AskOptions {
  voice?: boolean;
}

async function prepare(
  services: Services,
  chat: repo.ChatRecord,
  messages: Message[],
  question: string,
  voice = false,
): Promise<Omit<AnswerPlan, "seq" | "titleFrom">> {
  const project = chat.project_id ? await getProject(services, chat.project_id) : null;
  const [facts, skills, persona, policy, settings] = await Promise.all([
    relevantFacts(services, question),
    skillIndex(services).catch(() => [] as [string, string][]), // no list yet: none
    activePersona(services),
    mustBeActive(services),
    getUserSettings(services),
  ]);
  const [base, history] = buildChatContext({
    userName: services.user.name,
    summary: chat.summary,
    recent: messages.slice(chat.summarized),
    budgetChars: services.settings.chatContextChars,
    projectInstructions: project?.instructions ?? "",
    facts: facts.map((f) => f.content),
    skills,
    persona: persona.persona,
    rules: persona.rules,
  });
  let system = base;
  const intro = { answers: 0, over: false };
  if (chat.kind === "intro") {
    const answers = messages.filter((m) => m.role === "user");
    const skipped = answers.length > 0 && wantsSkip(answers[answers.length - 1].content);
    const n = skipped ? QUESTIONS : Math.min(answers.length, QUESTIONS);
    system += introNote(n, services.user.name);
    intro.answers = answers.length;
    intro.over = n >= QUESTIONS;
  }
  if (voice) system += VOICE_NOTE;
  const m365 = !!services.graph && settings.m365; // switched off on "O meu agente", or no Graph here
  const hidden = new Set(m365 ? [] : MYDATA_TOOLS.map((t) => t.name));
  return { chat, system, history, intro, voice, limits: policy.limits, hidden };
}

/**
 * A new question while a tool waits for a yes: that answer ends here, saying the action was not
 * done (else the old question stays unanswered and the model asks for the same thing again).
 */
async function closeWaitingRuns(services: Services, chatId: string): Promise<void> {
  for (const run of await waitingRuns(services, chatId)) {
    const pending = run.state.pending;
    if (!pending) continue;
    const note = `_Não fiz: ${pending.label} (ficou sem confirmação)._`;
    const messages = await repo.listMessages(services, chatId);
    await repo.addMessage(services, chatId, {
      seq: messages.length,
      role: "assistant",
      content: `${run.state.text.trimEnd()}\n\n${note}`.trim(),
      sources: run.state.sources,
      model: run.model,
      toolCalls: [...run.state.tools, { name: pending.call.name, status: "refused", label: `Sem confirmação: ${pending.label}` }],
    });
    await closeWaiting(services, run);
  }
}

/** Save the question; then the answer's events, as they come. */
export async function* ask(services: Services, chatId: string, content: string, options: AskOptions = {}): AsyncGenerator<AnswerEvent> {
  const voice = !!options.voice;
  await mustBeActive(services); // before the question is saved
  const chat = await ownChat(services, chatId);
  const question = content.trim();
  if (!question) throw badRequest("a pergunta está vazia");
  await closeWaitingRuns(services, chatId);
  const run = await startRun(services, chatId, resolveModel(services.settings, chat.model));
  try {
    const before = await repo.listMessages(services, chatId);
    const mine = await repo.addMessage(services, chatId, { seq: before.length, role: "user", content: question, voice });
    const messages = [...before, mine];
    const plan = await prepare(services, chat, messages, question, voice);
    const first = before.length === 0 && chat.title === DEFAULT_TITLE;
    yield* answer(services, run, { ...plan, seq: messages.length, titleFrom: first ? question : null }, newState());
  } catch (e) {
    await finishRun(services, run, "failed", newState(), null).catch(() => undefined);
    throw e;
  }
}

/** Answer the last question again (the last answer, if any, is replaced). */
export async function* retry(services: Services, chatId: string): AsyncGenerator<AnswerEvent> {
  const chat = await ownChat(services, chatId);
  const messages = await repo.listMessages(services, chatId);
  const last = messages[messages.length - 1];
  if (last?.role === "assistant" && chat.kind !== "intro") {
    await repo.deleteMessage(services, last.id);
    messages.pop();
  }
  const question = messages[messages.length - 1];
  if (!question || question.role !== "user") throw badRequest("não há nenhuma pergunta para responder outra vez");
  const run = await startRun(services, chatId, resolveModel(services.settings, chat.model));
  const plan = await prepare(services, { ...chat, summarized: Math.min(chat.summarized, messages.length - 1) }, messages, question.content);
  yield* answer(services, run, { ...plan, seq: messages.length, titleFrom: null }, newState());
}

/** The user's yes or no to an irreversible tool: the run carries on from there. */
export async function* confirm(
  services: Services,
  chatId: string,
  callId: string,
  approve: boolean,
  options: AskOptions = {},
): AsyncGenerator<AnswerEvent> {
  const chat = await ownChat(services, chatId);
  const waiting = (await waitingRuns(services, chatId)).find((r) => r.state.pending?.toolCallId === callId);
  if (!waiting) throw notFound("pedido de confirmação");
  const run = await resumeRun(services, waiting);
  const messages = await repo.listMessages(services, chatId);
  const question = messages[messages.length - 1]?.content ?? "";
  const plan = await prepare(services, chat, messages, question, !!options.voice);
  const first = messages.length === 1 && chat.title === DEFAULT_TITLE;
  yield* answer(services, run, { ...plan, seq: messages.length, titleFrom: first ? question : null }, waiting.state, approve);
}

function toolContext(services: Services, run: Run, plan: AnswerPlan, state: RunState): ToolContext {
  const external = externalTools();
  return {
    services,
    chatId: Number(plan.chat.id),
    runId: run.id,
    channel: plan.voice ? "voice" : "text",
    noTools: plan.chat.kind === "intro",
    confirmed: false,
    hidden: plan.hidden,
    limits: plan.limits,
    externalUsed: () => state.tools.some((t) => external.has(t.name) && t.status === "done"),
  };
}

/** The run itself: the loop's events out, then the answer saved and the run closed. */
async function* answer(services: Services, run: Run, plan: AnswerPlan, state: RunState, approve?: boolean): AsyncGenerator<AnswerEvent> {
  const ctx = toolContext(services, run, plan, state);
  let ended = false;
  try {
    try {
      if (approve !== undefined) yield* resolvePending(ctx, run, state, approve);
      if (!state.pending) yield* runAgent(ctx, run, plan.system, plan.history, state);
    } catch (e) {
      console.error(JSON.stringify({ msg: "BAIO: resposta", error: String(e) }));
      state.status = "failed";
      yield errorEvent(explain(e)) as AnswerEvent;
    }
    if (state.pending) {
      await pauseRun(services, run, state);
      ended = true;
      return;
    }
    if (state.status === "cancelled") yield errorEvent(CANCELLED) as AnswerEvent;
    const saved = await save(services, run, plan, state);
    await finishRun(services, run, RUN_STATUS[state.status], state, saved?.message.id ?? null);
    ended = true;
    if (saved) {
      yield { type: "done", message: saved.message, title: saved.title };
      void afterAnswer(services, plan, state).catch(() => undefined);
    }
  } finally {
    if (!ended) {
      // the screen stopped reading mid-answer (the page changed): keep what was written
      await save(services, run, plan, state).catch(() => undefined);
      await finishRun(services, run, "cancelled", state, null).catch(() => undefined);
    }
  }
}

/** The answer, as a message, and the chat's title (made from the first question). */
async function save(services: Services, run: Run, plan: AnswerPlan, state: RunState): Promise<{ message: Message; title: string } | null> {
  if (!state.text && !state.tools.length) return null;
  const chat = await repo.getChat(services, plan.chat.id);
  if (!chat) return null; // deleted while the answer was being written
  const message = await repo.addMessage(services, chat.id, {
    seq: plan.seq,
    role: "assistant",
    content: state.text,
    sources: state.sources,
    model: run.model,
    tokens: state.tokens || null,
    ms: Date.now() - run.started,
    toolCalls: state.tools,
    voice: plan.voice,
  });
  const title = plan.titleFrom !== null ? await makeTitle(services, plan.titleFrom, state.text) : chat.title;
  await repo.updateChat(services, chat.id, title !== chat.title ? { title } : {});
  return { message, title };
}

/** Once the answer is out: fold old messages, learn about the user (the welcome chat at its end). */
async function afterAnswer(services: Services, plan: AnswerPlan, state: RunState): Promise<void> {
  await foldOldMessages(services, plan.chat.id);
  const external = externalTools();
  const tainted = state.tools.some((t) => external.has(t.name) && t.status === "done");
  if (plan.chat.kind !== "intro") {
    const question = [...plan.history].reverse().find((h) => h.role === "user");
    await extractMemories(services, question?.text ?? "", state.text, tainted);
    return;
  }
  if (!plan.intro.over) return;
  const messages = await repo.listMessages(services, plan.chat.id);
  await learnFromTurns(services, messages.map((m) => ({ role: m.role, content: m.content })), tainted);
}

