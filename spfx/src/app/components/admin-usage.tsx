/**
 * Administração → Uso: what the models cost (usage/report.ts), by department, person, model and
 * day, the ones who spend most first, and the monthly budgets (BAIO_SETTINGS: usageUserBudget,
 * usageDepartmentBudgets) with a warning at 80% and over.
 */

import { AlertTriangle } from "lucide-react";
import { useEffect, useState } from "react";

import { messageOf } from "../../core/errors";
import type { UsageReport, UsageRow } from "../../usage/report";
import { cn } from "../lib/utils";
import { useApp } from "./app-shell";

export const RANGES = [7, 30, 90] as const;
export type Range = (typeof RANGES)[number];

const usd = (n: number): string => `${n.toLocaleString("pt-PT", { minimumFractionDigits: 2, maximumFractionDigits: 4 })} USD`;
const count = (n: number): string => n.toLocaleString("pt-PT");
const secs = (ms: number | null): string => (ms === null ? "—" : `${(ms / 1000).toFixed(1)} s`);

export function RangeSelect({ days, onChange }: { days: Range; onChange: (d: Range) => void }) {
  return (
    <select
      className="rounded-md border border-input bg-transparent px-2 py-1 text-sm"
      value={days}
      aria-label="Período"
      onChange={(e) => onChange(Number(e.target.value) as Range)}
    >
      {RANGES.map((d) => (
        <option key={d} value={d}>
          Últimos {d} dias
        </option>
      ))}
    </select>
  );
}

export function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-xl border border-border px-4 py-3">
      <div className="text-xs text-muted-foreground">{label}</div>
      <div className="mt-1 text-base font-medium tabular-nums">{value}</div>
    </div>
  );
}

export function AdminUsage() {
  const { api } = useApp();
  const [days, setDays] = useState<Range>(30);
  const [report, setReport] = useState<UsageReport | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let live = true;
    api.usage(days).then(
      (r) => {
        if (!live) return;
        setReport(r);
        setError("");
      },
      (e) => live && setError(messageOf(e)),
    );
    return () => {
      live = false;
    };
  }, [api, days]);

  const t = report?.total;
  return (
    <div className="space-y-6">
      <div className="flex items-center justify-between gap-3">
        <p className="text-sm text-muted-foreground">
          Cada chamada a um modelo: tokens, tempo e custo (com os preços de BAIO_SETTINGS; sem preço, custa 0).
        </p>
        <RangeSelect days={days} onChange={setDays} />
      </div>
      {error && <p className="text-sm text-destructive">{error}</p>}
      {t && (
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          <Stat label="Custo" value={usd(t.cost)} />
          <Stat label="Chamadas" value={count(t.calls)} />
          <Stat label="Tokens (entrada / saída)" value={`${count(t.tokens_in)} / ${count(t.tokens_out)}`} />
          <Stat label="Falhas" value={count(t.errors)} />
        </div>
      )}
      {!!report?.warnings.length && (
        <ul className="space-y-1 rounded-xl border border-amber-500/50 bg-amber-500/5 p-3 text-sm">
          {report.warnings.map((w) => (
            <li key={w} className="flex items-start gap-2">
              <AlertTriangle className="mt-0.5 size-4 shrink-0 text-amber-600" />
              {w}
            </li>
          ))}
        </ul>
      )}
      {report && report.by_day.length > 0 && <Days rows={report.by_day} />}
      {report && <Table title="Por departamento" rows={report.by_department} budgets />}
      {report && <Table title="Por utilizador" rows={report.by_user} budgets showDepartment />}
      {report && <Table title="Por modelo" rows={report.by_model} timing />}
      {report?.total.calls === 0 && <p className="text-sm text-muted-foreground">Ainda não há uso neste período.</p>}
    </div>
  );
}

/** The cost per day, as bars (the tooltip has the numbers). */
function Days({ rows }: { rows: UsageRow[] }) {
  const top = Math.max(...rows.map((r) => r.cost), 0.0001);
  return (
    <div>
      <h3 className="mb-2 text-sm font-medium">Custo por dia</h3>
      <div className="flex h-24 items-end gap-0.5 rounded-xl border border-border p-2" role="img" aria-label="Custo por dia">
        {rows.map((r) => (
          <div
            key={r.key}
            title={`${r.label}: ${usd(r.cost)} · ${count(r.calls)} chamadas`}
            className="min-w-1 flex-1 rounded-sm bg-brand/70"
            style={{ height: `${Math.max(4, (r.cost / top) * 100)}%` }}
          />
        ))}
      </div>
    </div>
  );
}

function Table({ title, rows, budgets, timing, showDepartment }: { title: string; rows: UsageRow[]; budgets?: boolean; timing?: boolean; showDepartment?: boolean }) {
  if (!rows.length) return null;
  return (
    <div>
      <h3 className="mb-2 text-sm font-medium">{title}</h3>
      <div className="overflow-x-auto rounded-xl border border-border">
        <table className="w-full text-sm">
          <thead className="bg-secondary/50 text-left text-xs text-muted-foreground">
            <tr>
              <th className="px-4 py-2 font-normal">Nome</th>
              <th className="px-4 py-2 text-right font-normal">Chamadas</th>
              <th className="px-4 py-2 text-right font-normal">Tokens</th>
              <th className="px-4 py-2 text-right font-normal">Custo</th>
              {timing && <th className="px-4 py-2 text-right font-normal">1.ª palavra / total</th>}
              {timing && <th className="px-4 py-2 text-right font-normal">Falhas</th>}
              {budgets && <th className="px-4 py-2 text-right font-normal">Este mês / orçamento</th>}
            </tr>
          </thead>
          <tbody className="divide-y divide-border">
            {rows.map((r) => (
              <tr key={r.key || r.label}>
                <td className="px-4 py-2">
                  <div>{r.label}</div>
                  {showDepartment && r.department && <div className="text-xs text-muted-foreground">{r.department}</div>}
                </td>
                <td className="px-4 py-2 text-right tabular-nums">{count(r.calls)}</td>
                <td className="px-4 py-2 text-right tabular-nums">{count(r.tokens_in + r.tokens_out)}</td>
                <td className="px-4 py-2 text-right tabular-nums">{usd(r.cost)}</td>
                {timing && (
                  <td className="px-4 py-2 text-right tabular-nums">
                    {secs(r.first_ms)} / {secs(r.ms)}
                  </td>
                )}
                {timing && <td className="px-4 py-2 text-right tabular-nums">{count(r.errors)}</td>}
                {budgets && (
                  <td className={cn("px-4 py-2 text-right tabular-nums", r.over === "over" && "text-destructive", r.over === "near" && "text-amber-600")}>
                    {usd(r.month_cost)}
                    {r.budget > 0 && ` / ${usd(r.budget)}`}
                  </td>
                )}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
