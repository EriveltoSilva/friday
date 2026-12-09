/**
 * Administração → Uso (agents/usage.py → report): what the models cost over the last days, by
 * department, person, model and day, the ones who spend most first; and each one's spending
 * this month against the budgets (settings.usageUserBudget, usageDepartmentBudgets), with a
 * warning at 80% and over. Budgets warn; they don't stop anyone.
 *
 *   const report = await usageReport(services, 30);
 */

import { requireAdmin } from "../admin/users";
import type { Settings } from "../core/config";
import type { Services } from "../core/context";
import { listItems } from "../core/items";
import { USAGE_LIST } from "../core/lists";
import { dayNum, USAGE_SELECT, type UsageLine } from "./meter";

export interface UsageTotals {
  calls: number;
  errors: number;
  tokens_in: number;
  tokens_out: number;
  cost: number;
}

export interface UsageRow extends UsageTotals {
  key: string;
  label: string;
  department: string;
  ms: number | null; // average per call
  first_ms: number | null; // average first piece of a streamed answer
  month_cost: number;
  budget: number; // 0: none
  over: "" | "near" | "over";
}

export interface UsageReport {
  days: number;
  total: UsageTotals;
  by_day: UsageRow[];
  by_department: UsageRow[];
  by_user: UsageRow[];
  by_model: UsageRow[];
  warnings: string[];
}

const NEAR = 0.8;
const NO_DEPARTMENT = "(sem departamento)";

interface Sum extends UsageTotals {
  key: string;
  label: string;
  department: string;
  ms: number;
  firstMs: number;
  streams: number;
  month: number;
}

const round = (n: number): number => Math.round(n * 1e6) / 1e6;

function empty(key: string, label: string, department = ""): Sum {
  return { key, label, department, calls: 0, errors: 0, tokens_in: 0, tokens_out: 0, cost: 0, ms: 0, firstMs: 0, streams: 0, month: 0 };
}

function add(sum: Sum, line: UsageLine, inPeriod: boolean, inMonth: boolean): void {
  if (inMonth) sum.month += line.Cost ?? 0;
  if (!inPeriod) return;
  sum.calls += line.Calls ?? 0;
  sum.errors += line.Errors ?? 0;
  sum.tokens_in += line.TokensIn ?? 0;
  sum.tokens_out += line.TokensOut ?? 0;
  sum.cost += line.Cost ?? 0;
  sum.ms += line.Ms ?? 0;
  sum.firstMs += line.FirstMs ?? 0;
  sum.streams += line.Streams ?? 0;
}

function overOf(spent: number, budget: number): UsageRow["over"] {
  if (!budget) return "";
  if (spent >= budget) return "over";
  return spent >= budget * NEAR ? "near" : "";
}

function row(sum: Sum, budget = 0): UsageRow {
  return {
    key: sum.key,
    label: sum.label,
    department: sum.department,
    calls: sum.calls,
    errors: sum.errors,
    tokens_in: sum.tokens_in,
    tokens_out: sum.tokens_out,
    cost: round(sum.cost),
    ms: sum.calls ? Math.round(sum.ms / sum.calls) : null,
    first_ms: sum.streams ? Math.round(sum.firstMs / sum.streams) : null,
    month_cost: round(sum.month),
    budget,
    over: overOf(sum.month, budget),
  };
}

/** The lines grouped by `keyOf`; the ones who spend most first. */
function grouped(lines: UsageLine[], from: number, month: number, keyOf: (l: UsageLine) => [string, string, string]): Sum[] {
  const sums = new Map<string, Sum>();
  for (const line of lines) {
    const [key, label, department] = keyOf(line);
    const sum = sums.get(key) ?? empty(key, label, department);
    add(sum, line, line.DayNum >= from, line.DayNum >= month);
    sums.set(key, sum);
  }
  return [...sums.values()].filter((s) => s.calls > 0 || s.month > 0).sort((a, b) => b.cost - a.cost || b.calls - a.calls);
}

const dayLabel = (n: number): string => `${Math.floor(n / 10_000)}-${String(Math.floor(n / 100) % 100).padStart(2, "0")}-${String(n % 100).padStart(2, "0")}`;
const departmentOf = (l: UsageLine): string => l.Department || NO_DEPARTMENT;
const usd = (n: number): string => `${n.toLocaleString("pt-PT", { maximumFractionDigits: 2 })} USD`;

function warningsOf(departments: UsageRow[], users: UsageRow[]): string[] {
  const line = (what: string, r: UsageRow): string =>
    `${what} ${r.label}: ${usd(r.month_cost)} este mês, ${r.over === "over" ? "acima do" : "perto do"} orçamento de ${usd(r.budget)}`;
  return [
    ...departments.filter((r) => r.over).map((r) => line("O departamento", r)),
    ...users.filter((r) => r.over).map((r) => line("Quem usa:", r)),
  ];
}

/** Build the report from the lines (pure: tested on its own). */
export function buildReport(settings: Settings, lines: UsageLine[], days: number, now: Date): UsageReport {
  const from = dayNum(new Date(now.getFullYear(), now.getMonth(), now.getDate() - days + 1));
  const month = dayNum(new Date(now.getFullYear(), now.getMonth(), 1));
  const budgetOf = (d: string): number => settings.usageDepartmentBudgets[d] ?? 0;
  const departments = grouped(lines, from, month, (l) => [departmentOf(l), departmentOf(l), ""]).map((s) => row(s, budgetOf(s.key)));
  const users = grouped(lines, from, month, (l) => [String(l.AuthorId), l.Title, l.Department ?? ""]).map((s) =>
    row(s, settings.usageUserBudget),
  );
  const models = grouped(lines, from, month, (l) => [l.Model, l.Model, ""]).map((s) => row(s));
  const byDay = grouped(lines, from, month, (l) => [String(l.DayNum), dayLabel(l.DayNum), ""])
    .filter((s) => s.calls > 0)
    .sort((a, b) => a.key.localeCompare(b.key))
    .map((s) => row(s));
  const total = models.reduce<UsageTotals>(
    (t, r) => ({
      calls: t.calls + r.calls,
      errors: t.errors + r.errors,
      tokens_in: t.tokens_in + r.tokens_in,
      tokens_out: t.tokens_out + r.tokens_out,
      cost: round(t.cost + r.cost),
    }),
    { calls: 0, errors: 0, tokens_in: 0, tokens_out: 0, cost: 0 },
  );
  return {
    days,
    total,
    by_day: byDay,
    by_department: departments.filter((r) => r.calls > 0),
    by_user: users.filter((r) => r.calls > 0),
    by_model: models.filter((r) => r.calls > 0),
    warnings: warningsOf(departments, users),
  };
}

export async function usageReport(services: Services, days: number, now = new Date()): Promise<UsageReport> {
  requireAdmin(services);
  const period = Math.min(366, Math.max(1, Math.floor(days)));
  const start = new Date(now.getFullYear(), now.getMonth(), now.getDate() - period + 1);
  const monthStart = new Date(now.getFullYear(), now.getMonth(), 1);
  const from = dayNum(start < monthStart ? start : monthStart);
  const lines = await listItems<UsageLine>(services.sp, USAGE_LIST, `${USAGE_SELECT}&$filter=DayNum ge ${from}&$top=5000`);
  return buildReport(services.settings, lines, period, now);
}
