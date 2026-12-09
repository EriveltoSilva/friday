/**
 * Agent runs (agents/runs.py): one answer = one run, kept in the BaioRuns list.
 *
 *   startRun(services, chatId, model)     one at a time per conversation, in this browser
 *   cancelRun(chatId)                     stop it (what it wrote is kept)
 *   pauseRun / finishRun                  waiting for a confirmation (its state saved), or ended
 *   waitingRuns(services, chatId)         a confirmation left open (after a reload too)
 *   recordCall(run, event)                the tool audit, saved with the run when it ends
 *   rateRun(services, answerId, rating)   the user's 👍/👎 on its answer, for the quality tab
 */

import type { Services } from "../core/context";
import { conflict } from "../core/errors";
import { addItem, fromJson, type ItemBase, listItems, toJson, updateItem } from "../core/items";
import { RUNS_LIST } from "../core/lists";
import { trim } from "./compact";
import type { RunState } from "./types";

export type RunStatus = "running" | "waiting" | "done" | "limit" | "cancelled" | "failed";

/** One tool call or model call of a run, for the audit and the admin's quality tab. */
export interface RunEvent {
  at: string;
  kind: "model" | "tool";
  name: string;
  status: string;
  ms: number | null;
  risk?: string;
  confirmed?: boolean;
  error?: string;
  tokens_in?: number;
  tokens_out?: number;
}

export interface Run {
  id: number;
  chatId: string;
  model: string;
  state: RunState | null;
  events: RunEvent[];
  controller: AbortController;
  started: number;
  ended?: boolean; // finished once: the audit flags a run that changes after it ended
}

interface RunRow extends ItemBase {
  ChatId: number;
  Status: string;
  Model: string | null;
  State: string | null;
  Events: string | null;
}

const active = new Map<string, Run>(); // chat id -> the run answering there now

export async function startRun(services: Services, chatId: string, model: string): Promise<Run> {
  if (active.has(chatId)) throw conflict("ainda estou a responder à pergunta anterior");
  const row = await addItem<RunRow>(services.sp, RUNS_LIST, {
    Title: `chat ${chatId}`,
    ChatId: Number(chatId),
    Status: "running",
    Model: model,
  });
  return register(row.Id, chatId, model, null, []);
}

function register(id: number, chatId: string, model: string, state: RunState | null, events: RunEvent[]): Run {
  const run: Run = { id, chatId, model, state, events, controller: new AbortController(), started: Date.now() };
  active.set(chatId, run);
  return run;
}

/** A run that waited for a confirmation takes up again (its saved state and audit). */
export async function resumeRun(services: Services, waiting: WaitingRun): Promise<Run> {
  if (active.has(waiting.chatId)) throw conflict("ainda estou a responder à pergunta anterior");
  await updateItem(services.sp, RUNS_LIST, waiting.id, { Status: "running" });
  return register(waiting.id, waiting.chatId, waiting.model, waiting.state, waiting.events);
}

/** Stop the answer in this chat; true when one was running. */
export function cancelRun(chatId: string): boolean {
  const run = active.get(chatId);
  run?.controller.abort();
  return !!run;
}

export const isBusy = (chatId: string): boolean => active.has(chatId);

/** The state to keep: old tool results cut, so it fits a list column. */
function storable(state: RunState): string {
  try {
    return toJson({ ...state, steps: trim(state.steps, state.digest) });
  } catch {
    return toJson({ ...state, steps: [] }); // too big even cut: the tool rounds are dropped
  }
}

export async function pauseRun(services: Services, run: Run, state: RunState): Promise<void> {
  active.delete(run.chatId);
  await updateItem(services.sp, RUNS_LIST, run.id, {
    Status: "waiting",
    State: storable(state),
    Events: toJson(run.events),
  });
}

export async function finishRun(
  services: Services,
  run: Run,
  status: RunStatus,
  state: RunState,
  answerId: string | null,
): Promise<void> {
  active.delete(run.chatId);
  if (run.ended) return;
  run.ended = true;
  await updateItem(services.sp, RUNS_LIST, run.id, {
    Status: status,
    State: "",
    Steps: state.nSteps,
    Tokens: state.tokens,
    DurationMs: Date.now() - run.started,
    AnswerId: answerId ? Number(answerId) : null,
    Events: toJson(run.events.slice(-200)),
  });
}

export interface WaitingRun {
  id: number;
  chatId: string;
  model: string;
  state: RunState;
  events: RunEvent[];
}

/** The runs of this chat waiting for the user's yes or no. */
export async function waitingRuns(services: Services, chatId: string): Promise<WaitingRun[]> {
  const rows = await listItems<RunRow>(
    services.sp,
    RUNS_LIST,
    `$select=Id,Created,Modified,ChatId,Status,Model,State,Events&$filter=ChatId eq ${Number(chatId)} and Status eq 'waiting' and AuthorId eq ${services.user.spId}`,
  );
  return rows.flatMap((r) => {
    const state = fromJson<RunState | null>(r.State, null);
    if (!state?.pending) return [];
    return [{ id: r.Id, chatId, model: r.Model ?? "", state, events: fromJson<RunEvent[]>(r.Events, []) }];
  });
}

/** Every run of mine waiting for a yes or no, in any chat (the brief's "À tua espera"). */
export async function allWaiting(services: Services): Promise<{ chatId: string; label: string; at: string }[]> {
  const rows = await listItems<RunRow>(
    services.sp,
    RUNS_LIST,
    `$select=Id,Created,Modified,ChatId,Status,State&$filter=Status eq 'waiting' and AuthorId eq ${services.user.spId}&$top=50`,
  );
  return rows.flatMap((r) => {
    const label = fromJson<RunState | null>(r.State, null)?.pending?.label;
    return label ? [{ chatId: String(r.ChatId), label, at: r.Modified }] : [];
  });
}

/** A waiting run that will never be answered (a new question came): closed as done. */
export function closeWaiting(services: Services, run: WaitingRun): Promise<void> {
  return updateItem(services.sp, RUNS_LIST, run.id, { Status: "done", State: "" });
}

/** The 👍/👎 given to an answer, on the run that wrote it. */
export async function rateRun(services: Services, answerId: string, rating: number | null): Promise<void> {
  const rows = await listItems<RunRow>(
    services.sp,
    RUNS_LIST,
    `$select=Id,Created,Modified,ChatId,Status&$filter=AuthorId eq ${services.user.spId} and AnswerId eq ${Number(answerId)}&$top=1`,
  );
  if (rows[0]) await updateItem(services.sp, RUNS_LIST, rows[0].Id, { Rating: rating });
}

export function recordCall(run: Run, event: Omit<RunEvent, "at" | "kind">): string {
  run.events.push({ at: new Date().toISOString(), kind: "tool", ...event });
  return `${run.id}:${run.events.length}`;
}
