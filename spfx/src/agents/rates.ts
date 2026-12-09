/**
 * How often a user may run a tool (agents/rates.py, agents/limits.py), counted in this
 * browser (0: no limit). The limit of a tool is, first found:
 *   1. this user's own for that tool (Administração → Utilizadores → Ferramentas)
 *   2. this user's own for every tool ("Geral")
 *   3. settings.toolRatePerMinute / toolRatePerHour (BAIO_SETTINGS), for everyone
 *
 *   tooFast(limitOf(settings, mine, "calculator"), "calculator") -> why it is refused now, or null
 */

import type { Settings } from "../core/config";

export interface ToolLimit {
  per_minute: number;
  per_hour: number;
}

/** What the administrator set for one user; nothing set: the defaults. */
export interface UserLimits {
  every: ToolLimit | null;
  tools: Record<string, ToolLimit>;
}

export const NO_LIMITS: UserLimits = { every: null, tools: {} };

const calls = new Map<string, number[]>(); // tool -> when it ran (ms), the last hour

export function defaultLimit(settings: Settings): ToolLimit {
  return { per_minute: settings.toolRatePerMinute, per_hour: settings.toolRatePerHour };
}

export function limitOf(settings: Settings, limits: UserLimits, tool: string): ToolLimit {
  return limits.tools[tool] ?? limits.every ?? defaultLimit(settings);
}

export function tooFast(limit: ToolLimit, tool: string, now = Date.now()): string | null {
  const recent = (calls.get(tool) ?? []).filter((t) => now - t < 3_600_000);
  const lastMinute = recent.filter((t) => now - t < 60_000).length;
  if (limit.per_minute && lastMinute >= limit.per_minute) {
    return `${tool} foi usado ${lastMinute} vezes no último minuto: espera um pouco`;
  }
  if (limit.per_hour && recent.length >= limit.per_hour) {
    return `${tool} foi usado ${recent.length} vezes na última hora: espera um pouco`;
  }
  calls.set(tool, [...recent, now]);
  return null;
}
