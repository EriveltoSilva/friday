/**
 * Administração → Qualidade (agents/quality.py): how the agent does, read from BaioRuns (the
 * owners see everyone's runs).
 *
 *   qualityStats(services, days)        per model: how its runs ended and the 👍/👎; per tool:
 *                                       its errors, refusals and confirmations
 *   recentRuns(services, filters)       the latest runs
 *   runDetail(services, id)             one run, step by step, and whether it changed after it ended
 *   auditCheck(services)                the latest runs checked against their versions
 *
 * The audit: the backend seals every run in an HMAC chain. A browser can't keep a secret, so
 * here SharePoint keeps the proof: BaioRuns has versioning on, and a run that ended must not
 * change after (only its 👍/👎 may). Item ids never repeat, so a missing id is a deleted run.
 * Whoever can manage the site can delete versions too: for a trail no one here can touch, use
 * Microsoft Purview's audit log.
 */

import type { RunEvent } from "../agents/runs";
import type { Services } from "../core/context";
import { notFound } from "../core/errors";
import { fromJson, getItem, type ItemBase, listItems } from "../core/items";
import { RUNS_LIST } from "../core/lists";
import { requireAdmin } from "./users";

export type Outcome = "ok" | "error" | "limit" | "cancelled";

export interface ModelStats {
  model: string;
  runs: number;
  ok: number;
  errors: number;
  limits: number;
  up: number;
  down: number;
  avg_ms: number | null;
  avg_tokens: number | null;
}

export interface ToolStats {
  tool: string;
  calls: number;
  errors: number;
  error_rate: number;
  refused: number;
  asked: number;
  avg_ms: number | null;
}

export interface QualityStats {
  days: number;
  runs: number;
  rated: number;
  up: number;
  down: number;
  satisfaction: number | null;
  models: ModelStats[];
  tools: ToolStats[];
}

export interface RunSummary {
  id: string;
  started_at: string;
  user: string;
  model: string;
  tools: number;
  duration_ms: number | null;
  outcome: Outcome | null; // null: running or waiting
  rating: number | null;
}

export interface RunDetail {
  run: RunSummary & { steps: number; tokens: number };
  events: RunEvent[];
  sealed: boolean; // ended, and nothing but its rating changed after
  changes: string[]; // what changed after it ended
}

export interface AuditCheck {
  ok: boolean;
  checked: number;
  changed: { id: string; fields: string[] }[];
  deleted: number;
  open: number; // running or waiting: nothing to check yet
}

interface RunRow extends ItemBase {
  ChatId: number | null;
  Status: string | null;
  Model: string | null;
  Steps: number | null;
  Tokens: number | null;
  DurationMs: number | null;
  Rating: number | null;
  Events: string | null;
  AuthorId: number;
  Author?: { Title?: string };
}

const SELECT = "$select=Id,Created,Modified,ChatId,Status,Model,Steps,Tokens,DurationMs,Rating,Events,AuthorId,Author/Title&$expand=Author";
const OUTCOMES: Record<string, Outcome> = { done: "ok", failed: "error", limit: "limit", cancelled: "cancelled" };
/** What a run that ended must keep: everything but its rating. */
const SEALED = ["Status", "Model", "Steps", "Tokens", "DurationMs", "Events", "ChatId", "AnswerId"];
const AUDIT_RUNS = 200;
const AUDIT_PARALLEL = 6;

const outcomeOf = (status: string | null): Outcome | null => OUTCOMES[status ?? ""] ?? null;
const average = (total: number, n: number): number | null => (n ? Math.round(total / n) : null);
const eventsOf = (row: RunRow): RunEvent[] => fromJson<RunEvent[]>(row.Events, []);

function summary(row: RunRow): RunSummary {
  return {
    id: String(row.Id),
    started_at: row.Created,
    user: row.Author?.Title ?? `utilizador ${row.AuthorId}`,
    model: row.Model ?? "",
    tools: eventsOf(row).filter((e) => e.kind === "tool").length,
    duration_ms: row.DurationMs,
    outcome: outcomeOf(row.Status),
    rating: row.Rating,
  };
}

async function runsSince(services: Services, days: number, now: Date): Promise<RunRow[]> {
  const from = new Date(now.getTime() - days * 86_400_000).toISOString();
  return listItems<RunRow>(services.sp, RUNS_LIST, `${SELECT}&$filter=Created ge datetime'${from}'&$top=5000`);
}

function modelStats(rows: RunRow[]): ModelStats[] {
  const by = new Map<string, ModelStats & { ms: number; timed: number; tokens: number }>();
  for (const r of rows) {
    const model = r.Model || "?";
    const s = by.get(model) ?? { model, runs: 0, ok: 0, errors: 0, limits: 0, up: 0, down: 0, avg_ms: null, avg_tokens: null, ms: 0, timed: 0, tokens: 0 };
    const outcome = outcomeOf(r.Status);
    s.runs += 1;
    s.ok += Number(outcome === "ok");
    s.errors += Number(outcome === "error");
    s.limits += Number(outcome === "limit");
    s.up += Number(r.Rating === 1);
    s.down += Number(r.Rating === -1);
    if (r.DurationMs !== null && r.DurationMs !== undefined) {
      s.ms += r.DurationMs;
      s.timed += 1;
    }
    s.tokens += r.Tokens ?? 0;
    by.set(model, s);
  }
  return [...by.values()]
    .map(({ ms, timed, tokens, ...s }) => ({ ...s, avg_ms: average(ms, timed), avg_tokens: average(tokens, s.runs) }))
    .sort((a, b) => b.runs - a.runs);
}

function toolStats(rows: RunRow[]): ToolStats[] {
  const by = new Map<string, ToolStats & { ms: number; timed: number }>();
  for (const e of rows.flatMap(eventsOf).filter((x) => x.kind === "tool")) {
    const s = by.get(e.name) ?? { tool: e.name, calls: 0, errors: 0, error_rate: 0, refused: 0, asked: 0, avg_ms: null, ms: 0, timed: 0 };
    s.calls += 1;
    s.errors += Number(e.status === "error");
    s.refused += Number(e.status === "refused");
    s.asked += Number(e.confirmed !== undefined);
    if (e.ms !== null) {
      s.ms += e.ms;
      s.timed += 1;
    }
    by.set(e.name, s);
  }
  return [...by.values()]
    .map(({ ms, timed, ...s }) => ({ ...s, error_rate: s.calls ? s.errors / s.calls : 0, avg_ms: average(ms, timed) }))
    .sort((a, b) => b.calls - a.calls);
}

export async function qualityStats(services: Services, days: number, now = new Date()): Promise<QualityStats> {
  requireAdmin(services);
  const rows = await runsSince(services, days, now);
  const up = rows.filter((r) => r.Rating === 1).length;
  const down = rows.filter((r) => r.Rating === -1).length;
  return {
    days,
    runs: rows.length,
    rated: up + down,
    up,
    down,
    satisfaction: up + down ? up / (up + down) : null,
    models: modelStats(rows),
    tools: toolStats(rows),
  };
}

export interface RunFilters {
  outcome?: Outcome | "";
  rating?: "1" | "-1" | "0" | "";
  limit?: number;
}

const STATUS_OF: Record<Outcome, string> = { ok: "done", error: "failed", limit: "limit", cancelled: "cancelled" };

export async function recentRuns(services: Services, filters: RunFilters = {}): Promise<RunSummary[]> {
  requireAdmin(services);
  const status = filters.outcome ? `&$filter=Status eq '${STATUS_OF[filters.outcome]}'` : "";
  const rows = await listItems<RunRow>(services.sp, RUNS_LIST, `${SELECT}${status}&$orderby=Id desc&$top=500`);
  const rated = (r: RunRow): boolean =>
    !filters.rating || (filters.rating === "0" ? !r.Rating : r.Rating === Number(filters.rating));
  return rows.filter(rated).slice(0, filters.limit ?? 50).map(summary);
}

type Version = Record<string, unknown>;

/** What changed after the run ended (the versions, oldest first). */
export function changedAfterEnd(versions: Version[]): string[] {
  const end = versions.findIndex((v) => outcomeOf(String(v.Status ?? "")) !== null);
  if (end < 0) return [];
  const sealed = versions[end];
  const changed = new Set<string>();
  for (const later of versions.slice(end + 1)) {
    for (const field of SEALED) {
      if (JSON.stringify(later[field] ?? null) !== JSON.stringify(sealed[field] ?? null)) changed.add(field);
    }
  }
  return [...changed];
}

async function versionsOf(services: Services, id: number): Promise<Version[]> {
  const res = await services.sp.get<{ value: Version[] }>(`${services.sp.list(RUNS_LIST)}/items(${id})/versions?$top=500`);
  return [...res.value].reverse(); // SharePoint gives the newest first
}

export async function runDetail(services: Services, id: string): Promise<RunDetail> {
  requireAdmin(services);
  const row = await getItem<RunRow>(services.sp, RUNS_LIST, Number(id));
  if (!row) throw notFound(`execução ${id}`);
  const changes = changedAfterEnd(await versionsOf(services, row.Id));
  return {
    run: { ...summary(row), steps: row.Steps ?? 0, tokens: row.Tokens ?? 0 },
    events: eventsOf(row),
    sealed: outcomeOf(row.Status) !== null && !changes.length,
    changes,
  };
}

/** Ids that should be there and aren't, between the lowest and the highest seen. */
export function missingIds(ids: number[]): number {
  if (!ids.length) return 0;
  return Math.max(...ids) - Math.min(...ids) + 1 - new Set(ids).size;
}

export async function auditCheck(services: Services): Promise<AuditCheck> {
  requireAdmin(services);
  const rows = await listItems<RunRow>(services.sp, RUNS_LIST, `$select=Id,Created,Modified,Status&$orderby=Id desc&$top=${AUDIT_RUNS}`);
  const ended = rows.filter((r) => outcomeOf(r.Status) !== null);
  const changed: AuditCheck["changed"] = [];
  for (let i = 0; i < ended.length; i += AUDIT_PARALLEL) {
    const batch = ended.slice(i, i + AUDIT_PARALLEL);
    const found = await Promise.all(batch.map(async (r) => ({ id: String(r.Id), fields: changedAfterEnd(await versionsOf(services, r.Id)) })));
    changed.push(...found.filter((f) => f.fields.length));
  }
  const deleted = missingIds(rows.map((r) => r.Id));
  return { ok: !changed.length && !deleted, checked: ended.length, changed, deleted, open: rows.length - ended.length };
}
