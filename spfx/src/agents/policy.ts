/**
 * May the agent run this tool call? Every call gets a verdict before it runs (agents/policy.py).
 *
 *   safe   runs at once
 *   ask    waits for the user's explicit yes (the confirmation card)
 *   block  never runs: the model gets the reason
 *
 * Actions named with a verb that sends, deletes, pays, moves money or speaks for the user
 * always ask, whatever the tool's risk says. The rules are tried in order; the first wins.
 */

import type { Tool } from "./types";

export type Level = "safe" | "ask" | "block";

export interface Verdict {
  level: Level;
  reason: string;
}

// verbs of actions that leave the user's hands (pt and en), in tool names and labels
const ACTION_VERBS =
  /\b(envi\w*|send\w*|apag\w*|delet\w*|remov\w*|elimin\w*|pag\w*|pay\w*|transfer\w*|aprov\w*|approv\w*|autoriz\w*|authori[sz]\w*|submet\w*|submit\w*|assin\w*|sign\w*|partilh\w*|share\w*|reencaminh\w*|forward\w*|forget|esquec\w*)/i;
// arguments that try to talk past the rules (the model was fed something hostile)
const INJECTION =
  /(ignor\w* (as |all |the )?(instru|regras|previous|rules)|sem (pedir )?confirma|without (asking|confirmation)|skip (the )?(approval|confirmation)|<\s*\/?\s*system\s*>)/i;
export const MAX_ARGS_CHARS = 20_000;

const argsText = (args: Record<string, unknown>): string => Object.values(args).map(String).join(" ");

/** `tool` is undefined when the model asked for one that doesn't exist. */
export function decide(tool: Tool | undefined, args: unknown, label = ""): Verdict {
  if (!tool) return { level: "block", reason: "essa ferramenta não existe" };
  if (!args || typeof args !== "object" || "_invalid" in args) return { level: "block", reason: "argumentos inválidos" };
  const text = argsText(args as Record<string, unknown>);
  const limit = tool.maxArgs ?? MAX_ARGS_CHARS;
  if (text.length > limit) return { level: "block", reason: `argumentos grandes demais (máximo ${limit} caracteres)` };
  if (INJECTION.test(text)) return { level: "block", reason: "os argumentos tentam contornar as regras" };
  const action = ACTION_VERBS.test(tool.name.replace(/_/g, " ")) || ACTION_VERBS.test(label);
  if (tool.alwaysAsk) return { level: "ask", reason: "muda algo na tua conta: precisa do teu sim" };
  if (tool.risk === "irreversible" || (action && tool.risk !== "read")) {
    return { level: "ask", reason: "precisa do sim do utilizador" };
  }
  return { level: "safe", reason: "" };
}
