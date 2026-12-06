"use client";

/**
 * How often one user may run each tool, per minute and per hour (0: no limit). The
 * defaults come from the server's settings (.env) and apply to everyone; what the
 * administrator changes here is that user's own, kept in the database. "Repor" puts them
 * back on the defaults (and they follow the settings again when those change).
 */

import { RotateCcw, X } from "lucide-react";
import { useEffect, useState } from "react";

import { Button } from "@/components/ui/button";
import { api, type ToolLimit, type ToolLimits } from "@/lib/api";
import { cn } from "@/lib/utils";

interface Row {
  per_minute: number;
  per_hour: number;
  own: boolean; // this user's (saved, or edited now)
}

const EVERY = "*";

function rowsOf(limits: ToolLimits): Record<string, Row> {
  const own = (l: ToolLimit) => l.source === "user" && (l.name === EVERY || !l.shared);
  return Object.fromEntries(
    [limits.every, ...limits.tools].map((l) => [
      l.name,
      { per_minute: l.per_minute, per_hour: l.per_hour, own: own(l) },
    ]),
  );
}

export function AdminLimits({ user, onClose }: { user: { id: string; full_name: string }; onClose: () => void }) {
  const url = `/admin/users/${user.id}/tool-limits`;
  const [limits, setLimits] = useState<ToolLimits | null>(null);
  const [rows, setRows] = useState<Record<string, Row>>({});
  const [error, setError] = useState("");
  const [saved, setSaved] = useState(false);

  useEffect(() => {
    api<ToolLimits>(url).then(
      (l) => {
        setLimits(l);
        setRows(rowsOf(l));
      },
      (e) => setError(e instanceof Error ? e.message : String(e)),
    );
  }, [url]);

  function edit(name: string, field: "per_minute" | "per_hour", value: string) {
    const n = Math.max(0, Math.floor(Number(value) || 0));
    setSaved(false);
    setRows((r) => ({ ...r, [name]: { ...r[name], [field]: n, own: true } }));
  }

  async function send(init: RequestInit) {
    setError("");
    try {
      const l = await api<ToolLimits>(url, init);
      setLimits(l);
      setRows(rowsOf(l));
      setSaved(true);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }

  function save() {
    const pick = (r: Row) => ({ per_minute: r.per_minute, per_hour: r.per_hour });
    const own = Object.entries(rows).filter(([, r]) => r.own);
    const every = own.find(([n]) => n === EVERY);
    const tools = Object.fromEntries(own.filter(([n]) => n !== EVERY).map(([n, r]) => [n, pick(r)]));
    void send({ method: "PUT", body: JSON.stringify({ every: every ? pick(every[1]) : null, tools }) });
  }

  const source = (l: ToolLimit) => {
    const r = rows[l.name];
    if (r?.own) return "deste utilizador";
    if (l.shared && l.name !== EVERY) return "o geral";
    return "do .env";
  };

  return (
    <section className="mt-6 rounded-xl border border-border p-4">
      <div className="mb-3 flex items-start gap-3">
        <div className="min-w-0 flex-1">
          <h3 className="font-medium">Limites de {user.full_name}</h3>
          <p className="text-xs text-muted-foreground">
            Quantas vezes pode usar cada ferramenta, por minuto e por hora (0: sem limite). Os valores por omissão vêm
            das definições do servidor (.env); o que mudares aqui fica só para este utilizador.
          </p>
        </div>
        <button onClick={onClose} title="Fechar" className="rounded-md p-1.5 text-muted-foreground hover:bg-accent">
          <X className="size-4" />
        </button>
      </div>
      {error && <p className="mb-3 text-sm text-destructive">{error}</p>}
      {limits && (
        <>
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
                {[limits.every, ...limits.tools].map((l) => (
                  <tr key={l.name} className={cn(l.name === EVERY && "bg-secondary/30")}>
                    <td className="px-3 py-1.5">
                      {l.name === EVERY ? (
                        <span className="font-medium">Geral (as que não têm limite próprio)</span>
                      ) : (
                        <code className="text-xs">{l.name}</code>
                      )}
                    </td>
                    {(["per_minute", "per_hour"] as const).map((f) => (
                      <td key={f} className="px-3 py-1.5">
                        <input
                          type="number"
                          min={0}
                          className="w-24 rounded-md border border-input bg-transparent px-2 py-1"
                          value={rows[l.name]?.[f] ?? 0}
                          onChange={(e) => edit(l.name, f, e.target.value)}
                        />
                      </td>
                    ))}
                    <td
                      className={cn(
                        "whitespace-nowrap px-3 py-1.5 text-xs",
                        rows[l.name]?.own ? "text-brand" : "text-muted-foreground",
                      )}
                    >
                      {source(l)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <div className="mt-3 flex items-center gap-2">
            <Button onClick={save}>Guardar</Button>
            <Button variant="outline" onClick={() => void send({ method: "DELETE" })}>
              <RotateCcw className="size-4" /> Repor o padrão
            </Button>
            {saved && <span className="text-xs text-muted-foreground">Guardado</span>}
          </div>
        </>
      )}
    </section>
  );
}
