/**
 * The tools the agent can call, each with its risk level (agents/tools/__init__.py):
 *
 *   read          runs at once                       (search_history, calculator)
 *   write         reversible: runs, the user sees it (remember)
 *   irreversible  only after the user says yes       (forget)
 *
 * The Microsoft 365 tools (mydata.ts) are hidden where there is no Graph (ToolContext.hidden).
 * The backend's tools that need a server or the PC (files on the server, commands, the web,
 * background agents, the PC) are not here: this runs in the browser.
 */

import type { Tool, ToolSpec } from "../types";
import { BRIEF_TOOLS } from "./brief";
import { CALC_TOOLS } from "./calc";
import { HISTORY_TOOLS } from "./history";
import { MEMORY_TOOLS } from "./memory";
import { MYDATA_TOOLS } from "./mydata";
import { SKILL_TOOLS } from "./skills";

const QUOTED = /«([^»]*)»/g;
const PATH = /(?:[A-Za-z]:\\|~?\/)?(?:[\w.-]+[/\\])+([\w.-]+)/g;
const SHOWN = 40; // characters of what was written that a label shows

/** A label without paths (just the file's name) and with what was written cut short. */
export function plain(label: string): string {
  return label
    .replace(PATH, "$1")
    .replace(QUOTED, (_m, inner: string) => {
      const text = inner.split(/\s+/).join(" ").trim();
      return text.length > SHOWN ? `«${text.slice(0, SHOWN).trimEnd()}…»` : `«${text}»`;
    })
    .trim();
}

/** The label in plain words, as the user sees it. */
export const say = (tool: Tool, args: Record<string, unknown>): string => plain(tool.label(args));

export const TOOLS: ReadonlyMap<string, Tool> = new Map(
  [...HISTORY_TOOLS, ...MEMORY_TOOLS, ...CALC_TOOLS, ...BRIEF_TOOLS, ...MYDATA_TOOLS, ...SKILL_TOOLS].map((t) => [t.name, t]),
);

export function specs(hidden: ReadonlySet<string> = new Set()): ToolSpec[] {
  return Array.from(TOOLS.values())
    .filter((t) => !hidden.has(t.name))
    .map((t) => ({ name: t.name, description: t.description, parameters: t.parameters }));
}

/** The tools that bring in what others wrote (Tool.external). */
export const externalTools = (): Set<string> =>
  new Set(Array.from(TOOLS.values()).filter((t) => t.external).map((t) => t.name));
