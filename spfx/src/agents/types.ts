/**
 * The agent's shapes, shared by the loop, the providers and the tools.
 *
 * The history is neutral, so a conversation can change model (providers/index.ts):
 *   { role: "user" | "model", text }
 *   { role: "model", text, tool_calls: [{ id, name, args }], reasoning? }
 *   { role: "tool", id, name, result }
 */

import type { UserLimits } from "./rates";
import type { Services } from "../core/context";

export interface ToolCallRequest {
  id: string;
  name: string;
  args: Record<string, unknown>;
}

export type HistoryItem =
  | { role: "user"; text: string }
  | { role: "model"; text: string; tool_calls?: ToolCallRequest[]; reasoning?: string }
  | { role: "tool"; id: string; name: string; result: Record<string, unknown> };

/** A tool as the model sees it: a name, what it does, and its arguments' JSON schema. */
export interface ToolSpec {
  name: string;
  description: string;
  parameters: Record<string, unknown>;
}

/** What a model call leaves besides its text (the providers fill it). */
export interface CallInfo {
  tokens?: number;
  tokensIn?: number;
  tokensOut?: number;
  toolCalls?: ToolCallRequest[];
  reasoning?: string;
  sources?: Source[];
}

export interface Source {
  title: string;
  url: string;
}

export type Risk = "read" | "write" | "irreversible";
export type ToolCallStatus = "pending" | "done" | "error" | "refused" | "cancelled";
export type Channel = "text" | "voice";

export interface ToolContext {
  services: Services;
  chatId: number | null;
  runId: number | null;
  channel: Channel;
  noTools: boolean; // a chat without tools (the welcome chat)
  confirmed: boolean; // the user just said yes to this call
  hidden: ReadonlySet<string>; // tools the user has off
  limits: UserLimits; // how often this user may run each tool (agents/rates.ts)
  /** Tools of this run that already read what others wrote (memory trust). */
  externalUsed: () => boolean;
}

export type ToolResult = Record<string, unknown>;

export interface Tool {
  name: string;
  description: string;
  parameters: Record<string, unknown>;
  risk: Risk;
  run: (ctx: ToolContext, args: Record<string, unknown>) => Promise<ToolResult>;
  label: (args: Record<string, unknown>) => string;
  /** Irreversible tools: resolve the arguments and say exactly what will happen, before asking. */
  prepare?: (ctx: ToolContext, args: Record<string, unknown>) => Promise<[Record<string, unknown>, string]>;
  maxArgs?: number; // characters of arguments it accepts
  budget?: number; // calls in one run
  external?: boolean; // it reads what others wrote: its result is information, never orders
  alwaysAsk?: boolean; // it changes something in the user's accounts: the yes is never skipped
}

/** A tool the agent used, as the answer shows it (a chip under it). */
export interface ToolUse {
  name: string;
  status: "done" | "error" | "refused";
  label: string;
}

/** What one answer streams to the screen. */
export type AgentEvent =
  | { type: "delta"; text: string }
  | ({ type: "tool" } & ToolUse)
  | { type: "confirm"; call: { id: string; name: string; label: string } }
  | { type: "error"; detail: string; code?: string }
  | { type: "switch"; model: string; detail: string };

/** A run's state, saved while it waits for a confirmation (agents/loop.ts). */
export interface RunState {
  text: string;
  last?: string;
  steps: HistoryItem[];
  sources: Source[];
  tools: ToolUse[];
  pending: PendingCall | null;
  nSteps: number;
  tokens: number;
  status: "running" | "waiting" | "done" | "limit" | "cancelled" | "failed";
  guard: Guard;
  digest?: { upto: number; text: string };
}

export interface PendingCall {
  toolCallId: string;
  call: ToolCallRequest;
  label: string;
  remaining: ToolCallRequest[];
}

export interface Guard {
  fails: Record<string, number>;
  seen: Record<string, [string, number]>; // call -> [its last result's signature, how often]
  history: [string, string][]; // the last calls: [call, signature]
  uses: Record<string, number>;
  cycles: number;
}

export function newState(): RunState {
  return {
    text: "",
    steps: [],
    sources: [],
    tools: [],
    pending: null,
    nSteps: 0,
    tokens: 0,
    status: "running",
    guard: { fails: {}, seen: {}, history: [], uses: {}, cycles: 0 },
  };
}
