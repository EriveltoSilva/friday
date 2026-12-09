/**
 * How often one user may run each tool, per minute and per hour (0: no limit). The defaults
 * come from BAIO_SETTINGS (toolRatePerMinute, toolRatePerHour) and apply to everyone; what the
 * administrator changes here is that user's own, kept in BaioUsers. "Repor" puts them back
 * on the defaults.
 */

import { RotateCcw, X } from "lucide-react";
import { useState } from "react";

import type { UserSummary } from "../../admin/users";
import type { ToolLimit, UserLimits } from "../../agents/rates";
import { cn } from "../lib/utils";
import { useApp } from "./app-shell";
import { Button } from "./ui/button";

const EVERY = "*";

interface Row extends ToolLimit {
  own: boolean; // this user's (saved, or edited now)
}

function rowsOf(names: string[], every: ToolLimit, limits: UserLimits): Record<string, Row> {
  const general: Row = limits.every ? { ...limits.every, own: true } : { ...every, own: false };
  const rows: Record<string, Row> = { [EVERY]: general };
  for (const name of names) {
    const own = limits.tools[name];
    rows[name] = own ? { ...own, own: true } : { per_minute: general.per_minute, per_hour: general.per_hour, own: false };
  }
  return rows;
}

function limitsOf(rows: Record<string, Row>): UserLimits {
  const pick = (r: Row): ToolLimit => ({ per_minute: r.per_minute, per_hour: r.per_hour });
  const tools: Record<string, ToolLimit> = {};
  for (const [name, r] of Object.entries(rows)) if (name !== EVERY && r.own) tools[name] = pick(r);
  return { every: rows[EVERY].own ? pick(rows[EVERY]) : null, tools };
}

export function AdminLimits({
  user,
  onSave,
  onClose,
}: {
  user: UserSummary;
  onSave: (limits: UserLimits) => Promise<boolean>;
  onClose: () => void;
}) {
  const { api } = useApp();
  const defaults = api.toolLimitDefaults();
  const [rows, setRows] = useState(() => rowsOf(defaults.tools, defaults.every, user.limits));
  const [saved, setSaved] = useState(false);

  function edit(name: string, key: keyof ToolLimit, value: string) {
    const n = Math.max(0, Math.floor(Number(value) || 0));
    setSaved(false);
    setRows((r) => ({ ...r, [name]: { ...r[name], [key]: n, own: true } }));
  }

  async function save(limits: UserLimits) {
    if (!(await onSave(limits))) return;
    setRows(rowsOf(defaults.tools, defaults.every, limits));
    setSaved(true);
  }

  const names = [EVERY, ...defaults.tools];
  return (
    <section className="mt-6 rounded-xl border border-border p-4">
      <div className="mb-3 flex items-start gap-3">
        <div className="min-w-0 flex-1">
          <h3 className="font-medium">Limites de {user.name}</h3>
          <p className="text-xs text-muted-foreground">
            Quantas vezes pode usar cada ferramenta, por minuto e por hora (0: sem limite). Os valores por omissão vêm das definições
            no SharePoint (BAIO_SETTINGS); o que mudares aqui fica só para esta pessoa.
          </p>
        </div>
        <button onClick={onClose} title="Fechar" className="rounded-md p-1.5 text-muted-foreground hover:bg-accent">
          <X className="size-4" />
        </button>
      </div>
      <div className="max-h-[28rem] overflow-y-auto rounded-lg border border-border">
        <table className="w-full text-sm">
          <thead className="sticky top-0 bg-secondary text-left text-xs text-muted-foreground">
            <tr>
              <th className="px-3 py-2 font-normal">Ferramenta</th>
              <th className="px-3 py-2 font-normal">Por minuto</th>
              <th className="px-3 py-2 font-normal">Por hora</th>
              <th className="px-3 py-2 font-normal">Origem</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-border">
            {names.map((name) => (
              <tr key={name} className={cn(name === EVERY && "bg-secondary/30")}>
                <td className="px-3 py-1.5">
                  {name === EVERY ? <span className="font-medium">Geral (as que não têm limite próprio)</span> : <code className="text-xs">{name}</code>}
                </td>
                {(["per_minute", "per_hour"] as const).map((key) => (
                  <td key={key} className="px-3 py-1.5">
                    <input
                      type="number"
                      min={0}
                      aria-label={`${name === EVERY ? "Geral" : name}: ${key === "per_minute" ? "por minuto" : "por hora"}`}
                      className="w-24 rounded-md border border-input bg-transparent px-2 py-1"
                      value={rows[name][key]}
                      onChange={(e) => edit(name, key, e.target.value)}
                    />
                  </td>
                ))}
                <td className={cn("px-3 py-1.5 text-xs whitespace-nowrap", rows[name].own ? "text-brand" : "text-muted-foreground")}>
                  {rows[name].own ? "desta pessoa" : name === EVERY ? "o padrão" : "o geral"}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <div className="mt-3 flex items-center gap-2">
        <Button onClick={() => void save(limitsOf(rows))}>Guardar</Button>
        <Button variant="outline" onClick={() => void save({ every: null, tools: {} })}>
          <RotateCcw className="size-4" /> Repor o padrão
        </Button>
        {saved && <span className="text-xs text-muted-foreground">Guardado</span>}
      </div>
    </section>
  );
}
