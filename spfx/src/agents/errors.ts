/**
 * What the user reads when something fails: a stable code and one short line saying what
 * happened and what to do (backend agents/errors.py). The raw error goes to the console.
 *
 *   explain(error) -> { code, line, kind }
 *
 * `kind` (auth, credit, limit, busy, down, missing) says another model could take over.
 */

import { noteError } from "../core/last-error";
import type { AgentEvent } from "./types";

export interface AgentError {
  code: string;
  line: string;
  kind?: string;
}

type Match = (status: number | null, text: string) => boolean;

const byStatus =
  (...codes: number[]): Match =>
  (status) =>
    status !== null && codes.includes(status);
const byWords =
  (pattern: RegExp): Match =>
  (_status, text) =>
    pattern.test(text);
const any =
  (...matches: Match[]): Match =>
  (status, text) =>
    matches.some((m) => m(status, text));

const CREDIT = any(byStatus(402), byWords(/insufficient (balance|credit|funds)|billing|credit/));
const LIMIT = any(byStatus(429), byWords(/quota|resource.?exhausted|rate.?limit/));
const AUTH = any(byStatus(401, 403), byWords(/api.?key|permission.?denied|unauthori[sz]ed/));
const TOO_LONG = byWords(/context.{0,20}(length|window|too long)|too many tokens|maximum context/);
const FILTERED = byWords(/safety|content.?filter|blocked.{0,20}(prompt|response)/);
const MISSING = any(byStatus(404), byWords(/model.{0,30}not (found|exist)/));
const BUSY = any(byStatus(503), byWords(/overloaded|unavailable|try again later/));
const NETWORK = byWords(/failed to fetch|networkerror|load failed|network request failed/);

const RULES: [string, string | undefined, Match, string][] = [
  ["E12", "credit", CREDIT, "Acabou o crédito deste modelo. Escolhe outro."],
  ["E11", "limit", LIMIT, "Este modelo está sem quota. Escolhe outro ou espera."],
  ["E10", "auth", AUTH, "A chave do modelo foi recusada. Avisa o administrador."],
  ["E16", undefined, TOO_LONG, "A conversa ficou longa demais. Começa uma nova."],
  ["E17", undefined, FILTERED, "O modelo recusou responder. Pergunta de outra forma."],
  ["E15", "missing", MISSING, "Este modelo não existe aqui. Escolhe outro."],
  ["E13", "busy", BUSY, "O modelo está ocupado. Tenta daqui a pouco."],
  ["E14", "down", byStatus(500, 502, 504), "O modelo está em baixo. Tenta daqui a pouco."],
  ["E18", "down", NETWORK, "Não consegui ligar ao modelo. Tenta outra vez."],
  ["E19", undefined, byWords(/stalled/), "O modelo deixou de responder. Tenta outra vez."],
];

const FALLBACK: AgentError = { code: "E20", line: "O modelo falhou (E20). Tenta outra vez." };

// the agent's own stops (agents/loop.ts)
export const STEPS: AgentError = { code: "E30", line: "Parei aqui: atingi o limite de passos." };
export const TOKENS: AgentError = { code: "E31", line: "Parei aqui: atingi o limite de tokens." };
export const TIME: AgentError = { code: "E32", line: "Parei aqui: a resposta passou do tempo máximo." };
export const CANCELLED: AgentError = { code: "E33", line: "Interrompido." };

function statusOf(error: unknown): number | null {
  const status = (error as { status?: unknown })?.status;
  return typeof status === "number" ? status : null;
}

export function explain(error: unknown): AgentError {
  const status = statusOf(error);
  const text = `${(error as Error)?.name ?? ""} ${(error as Error)?.message ?? String(error)}`.toLowerCase();
  for (const [code, kind, match, line] of RULES) {
    if (match(status, text)) return { code, line, kind };
  }
  // a missing setting (501) says itself what is missing
  if (status === 501 && error instanceof Error) return { code: "E01", line: error.message };
  return FALLBACK;
}

/** The event the chat shows. */
export function errorEvent(error: AgentError): AgentEvent {
  noteError(`${error.code}: ${error.line}`);
  return { type: "error", detail: error.line, code: error.code };
}
