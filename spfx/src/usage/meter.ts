/**
 * What each model call used and cost (agents/usage.py), counted once per person, day and
 * model in BaioUsage: one line a day per model, not one per call, so the list stays small.
 *
 *   await recordUsage(services, { model, tokensIn, tokensOut, ms, firstMs, ok: true });
 *
 * Called by agents/runtime.ts for every call (answers, titles, summaries, the memory, the
 * brief). It never fails the call it measures. Two tabs of the same person writing at the
 * same second may lose one call: the counts are for costs, not for billing.
 */

import { myPolicy } from "../admin/users";
import type { Settings } from "../core/config";
import type { Services } from "../core/context";
import { addItem, type ItemBase, listItems, updateItem } from "../core/items";
import { USAGE_LIST } from "../core/lists";

export interface CallMeasure {
  model: string;
  tokensIn: number;
  tokensOut: number;
  ms: number;
  firstMs: number | null; // the first piece of the answer (streamed calls)
  ok: boolean;
}

export interface UsageLine extends ItemBase {
  Title: string;
  DayNum: number;
  Model: string;
  Department: string | null;
  Calls: number | null;
  Errors: number | null;
  TokensIn: number | null;
  TokensOut: number | null;
  Cost: number | null;
  Ms: number | null;
  FirstMs: number | null; // the sum over the streamed calls
  Streams: number | null; // how many calls were streamed (the average first piece: FirstMs / Streams)
  AuthorId: number;
}

export const USAGE_SELECT = "$select=Id,Created,Modified,Title,DayNum,Model,Department,Calls,Errors,TokensIn,TokensOut,Cost,Ms,FirstMs,Streams,AuthorId";

let queue: Promise<void> = Promise.resolve(); // one write at a time from this page
const departments = new WeakMap<object, Promise<string>>(); // mine, looked up once per page (site connection)

/** 2026-12-09 (local) -> 20261209. */
export function dayNum(d: Date): number {
  return d.getFullYear() * 10_000 + (d.getMonth() + 1) * 100 + d.getDate();
}

/** USD, from the prices in the settings (per million tokens in, out); no price: 0. */
export function costOf(settings: Settings, model: string, tokensIn: number, tokensOut: number): number {
  const price = settings.modelPrices[model];
  if (!price || price.length < 2) return 0;
  return Math.round(((tokensIn * price[0] + tokensOut * price[1]) / 1_000_000) * 1e6) / 1e6;
}

export function recordUsage(services: Services, measure: CallMeasure, now = new Date()): Promise<void> {
  queue = queue
    .then(() => addToLine(services, measure, now))
    .catch((e) => console.warn(JSON.stringify({ msg: "BAIO: uso", error: String(e) })));
  return queue;
}

async function findLine(services: Services, day: number, model: string): Promise<UsageLine | undefined> {
  const rows = await listItems<UsageLine>(
    services.sp,
    USAGE_LIST,
    `${USAGE_SELECT}&$filter=AuthorId eq ${services.user.spId} and DayNum eq ${day}&$top=100`,
  );
  return rows.find((r) => r.Model === model);
}

async function addToLine(services: Services, m: CallMeasure, now: Date): Promise<void> {
  const day = dayNum(now);
  const line = await findLine(services, day, m.model);
  const streamed = m.firstMs === null ? 0 : 1;
  const cost = costOf(services.settings, m.model, m.tokensIn, m.tokensOut);
  if (!line) {
    await addItem<UsageLine>(services.sp, USAGE_LIST, {
      Title: services.user.name,
      DayNum: day,
      Model: m.model,
      Department: await myDepartment(services),
      Calls: 1,
      Errors: m.ok ? 0 : 1,
      TokensIn: m.tokensIn,
      TokensOut: m.tokensOut,
      Cost: cost,
      Ms: m.ms,
      FirstMs: m.firstMs ?? 0,
      Streams: streamed,
    });
    return;
  }
  await updateItem(services.sp, USAGE_LIST, line.Id, {
    Calls: (line.Calls ?? 0) + 1,
    Errors: (line.Errors ?? 0) + (m.ok ? 0 : 1),
    TokensIn: (line.TokensIn ?? 0) + m.tokensIn,
    TokensOut: (line.TokensOut ?? 0) + m.tokensOut,
    Cost: Math.round(((line.Cost ?? 0) + cost) * 1e6) / 1e6,
    Ms: (line.Ms ?? 0) + m.ms,
    FirstMs: (line.FirstMs ?? 0) + (m.firstMs ?? 0),
    Streams: (line.Streams ?? 0) + streamed,
  });
}

/** The one the administrator set, else the one in Entra (Microsoft 365), else "". */
function myDepartment(services: Services): Promise<string> {
  let found = departments.get(services.sp);
  if (!found) {
    found = (async () => {
      const set = (await myPolicy(services).catch(() => null))?.department;
      if (set) return set;
      const me = await services.graph?.get<{ department?: string | null }>("/me?$select=department").catch(() => null);
      return me?.department ?? "";
    })();
    departments.set(services.sp, found);
  }
  return found;
}
