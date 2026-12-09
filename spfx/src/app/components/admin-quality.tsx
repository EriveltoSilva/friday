/**
 * Administração → Qualidade: how the agent does (admin/quality.ts): per model, how its runs
 * ended and the users' 👍/👎; per tool, its errors and refusals. The latest runs, each opened as
 * a timeline of its model and tool calls. And the audit: the latest runs checked against
 * their SharePoint versions (nothing changed after it ended) and their ids (none deleted).
 */

import { CheckCircle2, ShieldAlert, ShieldCheck, ThumbsDown, ThumbsUp, X } from "lucide-react";
import type { ReactNode } from "react";
import { useEffect, useState } from "react";

import type { AuditCheck, Outcome, QualityStats, RunDetail, RunFilters, RunSummary } from "../../admin/quality";
import { messageOf } from "../../core/errors";
import { cn } from "../lib/utils";
import { type Range, RangeSelect, Stat } from "./admin-usage";
import { useApp } from "./app-shell";
import { Button } from "./ui/button";

const OUTCOMES: Record<Outcome, string> = { ok: "Concluída", error: "Falhou", limit: "Limite", cancelled: "Cancelada" };
const pct = (n: number): string => `${Math.round(n * 100)}%`;
const secs = (ms: number | null | undefined): string => (ms === null || ms === undefined ? "—" : `${(ms / 1000).toFixed(1)} s`);
const when = (iso: string): string => new Date(iso).toLocaleString("pt-PT", { dateStyle: "short", timeStyle: "short" });
const cell = "px-4 py-2 text-right tabular-nums whitespace-nowrap";

export function AdminQuality() {
  const { api } = useApp();
  const [days, setDays] = useState<Range>(30);
  const [stats, setStats] = useState<QualityStats | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let live = true;
    api.quality(days).then(
      (r) => {
        if (!live) return;
        setStats(r);
        setError("");
      },
      (e) => live && setError(messageOf(e)),
    );
    return () => {
      live = false;
    };
  }, [api, days]);

  return (
    <div className="space-y-8">
      <div className="flex items-center justify-between gap-3">
        <p className="text-sm text-muted-foreground">Como correm as execuções do agente e o que as pessoas acham das respostas.</p>
        <RangeSelect days={days} onChange={setDays} />
      </div>
      {error && <p className="text-sm text-destructive">{error}</p>}
      {stats && (
        <>
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            <Stat label="Execuções" value={stats.runs.toLocaleString("pt-PT")} />
            <Stat label="Avaliadas" value={stats.rated.toLocaleString("pt-PT")} />
            <Stat label="👍 / 👎" value={`${stats.up} / ${stats.down}`} />
            <Stat label="Satisfação" value={stats.satisfaction === null ? "—" : pct(stats.satisfaction)} />
          </div>
          <Models stats={stats} />
          <Tools stats={stats} />
        </>
      )}
      <Runs />
      <Audit />
    </div>
  );
}

function Table({ title, head, children }: { title: string; head: string[]; children: ReactNode }) {
  return (
    <div>
      <h3 className="mb-2 text-sm font-medium">{title}</h3>
      <div className="overflow-x-auto rounded-xl border border-border">
        <table className="w-full text-sm">
          <thead className="bg-secondary/50 text-left text-xs text-muted-foreground">
            <tr>
              {head.map((h, i) => (
                <th key={h} className={cn("px-4 py-2 font-normal whitespace-nowrap", i > 0 && "text-right")}>
                  {h}
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y divide-border">{children}</tbody>
        </table>
      </div>
    </div>
  );
}

function Models({ stats }: { stats: QualityStats }) {
  if (!stats.models.length) return <p className="text-sm text-muted-foreground">Ainda não há execuções neste período.</p>;
  return (
    <Table title="Por modelo" head={["Modelo", "Execuções", "Concluídas", "Falhas", "Limites", "👍 / 👎", "Duração", "Tokens"]}>
      {stats.models.map((m) => (
        <tr key={m.model}>
          <td className="px-4 py-2 whitespace-nowrap">{m.model}</td>
          <td className={cell}>{m.runs}</td>
          <td className={cell}>{m.runs ? pct(m.ok / m.runs) : "—"}</td>
          <td className={cn(cell, m.errors > 0 && "text-destructive")}>{m.errors}</td>
          <td className={cell}>{m.limits}</td>
          <td className={cell}>
            {m.up} / {m.down}
          </td>
          <td className={cell}>{secs(m.avg_ms)}</td>
          <td className={cell}>{m.avg_tokens?.toLocaleString("pt-PT") ?? "—"}</td>
        </tr>
      ))}
    </Table>
  );
}

function Tools({ stats }: { stats: QualityStats }) {
  if (!stats.tools.length) return null;
  return (
    <Table title="Por ferramenta" head={["Ferramenta", "Chamadas", "Falhas", "Taxa de falha", "Recusadas", "Pediram o sim", "Tempo médio"]}>
      {stats.tools.map((t) => (
        <tr key={t.tool}>
          <td className="px-4 py-2 font-mono text-xs">{t.tool}</td>
          <td className={cell}>{t.calls}</td>
          <td className={cell}>{t.errors}</td>
          <td className={cn(cell, t.error_rate >= 0.2 && "text-destructive", t.error_rate >= 0.05 && t.error_rate < 0.2 && "text-amber-600")}>
            {pct(t.error_rate)}
          </td>
          <td className={cell}>{t.refused}</td>
          <td className={cell}>{t.asked}</td>
          <td className={cell}>{secs(t.avg_ms)}</td>
        </tr>
      ))}
    </Table>
  );
}

function Runs() {
  const { api } = useApp();
  const [outcome, setOutcome] = useState<RunFilters["outcome"]>("");
  const [rating, setRating] = useState<RunFilters["rating"]>("");
  const [runs, setRuns] = useState<RunSummary[] | null>(null);
  const [open, setOpen] = useState<string | null>(null);

  useEffect(() => {
    let live = true;
    api.runs({ outcome, rating, limit: 50 }).then(
      (r) => live && setRuns(r),
      () => live && setRuns([]),
    );
    return () => {
      live = false;
    };
  }, [api, outcome, rating]);

  const select = "rounded-md border border-input bg-transparent px-2 py-1 text-sm";
  return (
    <div>
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-sm font-medium">Execuções recentes</h3>
        <div className="flex gap-2">
          <select className={select} value={outcome} aria-label="Resultado" onChange={(e) => setOutcome(e.target.value as RunFilters["outcome"])}>
            <option value="">Todos os resultados</option>
            {Object.entries(OUTCOMES).map(([k, v]) => (
              <option key={k} value={k}>
                {v}
              </option>
            ))}
          </select>
          <select className={select} value={rating} aria-label="Avaliação" onChange={(e) => setRating(e.target.value as RunFilters["rating"])}>
            <option value="">Todas as avaliações</option>
            <option value="1">👍</option>
            <option value="-1">👎</option>
            <option value="0">Sem avaliação</option>
          </select>
        </div>
      </div>
      {runs && !runs.length && <p className="text-sm text-muted-foreground">Nenhuma execução.</p>}
      {!!runs?.length && (
        <ul className="divide-y divide-border rounded-xl border border-border text-sm">
          {runs.map((r) => (
            <li key={r.id}>
              <button
                className="flex w-full items-center gap-3 px-4 py-2 text-left hover:bg-secondary/40"
                onClick={() => setOpen(open === r.id ? null : r.id)}
                aria-expanded={open === r.id}
              >
                <span className="w-28 shrink-0 text-xs text-muted-foreground tabular-nums">{when(r.started_at)}</span>
                <span className="min-w-0 flex-1 truncate">{r.user}</span>
                <span className="hidden truncate text-xs text-muted-foreground sm:inline">{r.model}</span>
                <span className="text-xs text-muted-foreground tabular-nums">
                  {r.tools} ferr. · {secs(r.duration_ms)}
                </span>
                <OutcomeBadge value={r.outcome} />
                <Rating value={r.rating} />
              </button>
              {open === r.id && <Timeline id={r.id} />}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function OutcomeBadge({ value }: { value: Outcome | null }) {
  return (
    <span
      className={cn(
        "w-20 shrink-0 rounded-full px-2 py-0.5 text-center text-xs",
        value === "ok" && "bg-emerald-500/10 text-emerald-700",
        value === "error" && "bg-destructive/10 text-destructive",
        (value === "limit" || value === "cancelled") && "bg-amber-500/10 text-amber-700",
        !value && "bg-secondary text-muted-foreground",
      )}
    >
      {value ? OUTCOMES[value] : "A correr"}
    </span>
  );
}

function Rating({ value }: { value: number | null }) {
  if (value === 1) return <ThumbsUp className="size-4 shrink-0 text-brand" aria-label="Boa resposta" />;
  if (value === -1) return <ThumbsDown className="size-4 shrink-0 text-destructive" aria-label="Má resposta" />;
  return <span className="size-4 shrink-0" />;
}

/** One run, step by step: what the model was asked and what the tools did. */
function Timeline({ id }: { id: string }) {
  const { api } = useApp();
  const [detail, setDetail] = useState<RunDetail | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    api.run(id).then(setDetail, (e) => setError(messageOf(e)));
  }, [api, id]);

  if (error) return <p className="px-4 pb-3 text-sm text-destructive">{error}</p>;
  if (!detail) return <p className="px-4 pb-3 text-sm text-muted-foreground">A carregar…</p>;
  const start = new Date(detail.events[0]?.at ?? detail.run.started_at).getTime();
  return (
    <div className="space-y-2 bg-secondary/20 px-4 py-3">
      <p className="flex items-center gap-1.5 text-xs text-muted-foreground">
        {detail.sealed ? <ShieldCheck className="size-3.5 text-emerald-600" /> : <ShieldAlert className="size-3.5 text-amber-600" />}
        {detail.sealed
          ? "Sem alterações depois de terminar"
          : detail.changes.length
            ? `Alterada depois de terminar: ${detail.changes.join(", ")}`
            : "Ainda a correr ou à espera de um sim"}
        {" · "}
        {detail.run.steps} passos · {detail.run.tokens.toLocaleString("pt-PT")} tokens
      </p>
      <ol className="space-y-1">
        {detail.events.map((e, i) => (
          <li key={i} className="flex items-start gap-3 text-xs">
            <span className="w-14 shrink-0 text-right text-muted-foreground tabular-nums">+{((new Date(e.at).getTime() - start) / 1000).toFixed(1)} s</span>
            <span className={cn("w-12 shrink-0", e.kind === "model" ? "text-brand" : "text-foreground")}>{e.kind === "model" ? "modelo" : "ferram."}</span>
            <div className="min-w-0 flex-1">
              <span className="font-mono">{e.name}</span>{" "}
              <span className={cn(e.status !== "ok" && e.status !== "done" && "text-destructive")}>{e.status}</span>
              {e.ms !== null && <span className="text-muted-foreground"> · {secs(e.ms)}</span>}
              {e.kind === "model" && (
                <span className="text-muted-foreground">
                  {" "}
                  · {e.tokens_in ?? 0} → {e.tokens_out ?? 0} tokens
                </span>
              )}
              {e.confirmed !== undefined && <span className="text-muted-foreground"> · {e.confirmed ? "confirmada" : "sem confirmação"}</span>}
              {e.error && <div className="text-destructive">{e.error}</div>}
            </div>
          </li>
        ))}
      </ol>
    </div>
  );
}

function Audit() {
  const { api } = useApp();
  const [check, setCheck] = useState<AuditCheck | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const run = (): void => {
    setBusy(true);
    api
      .audit()
      .then(
        (r) => {
          setCheck(r);
          setError("");
        },
        (e) => setError(messageOf(e)),
      )
      .finally(() => setBusy(false));
  };

  return (
    <div className="rounded-xl border border-border p-4">
      <div className="flex items-center justify-between gap-3">
        <div>
          <h3 className="text-sm font-medium">Auditoria</h3>
          <p className="text-xs text-muted-foreground">
            O SharePoint guarda cada versão das execuções. Verificar confirma, nas últimas 200, que nenhuma mudou depois de terminar (só
            a avaliação pode) e que nenhuma foi apagada. Para um registo que nem os donos do site alteram, usa o registo de auditoria do
            Microsoft Purview.
          </p>
        </div>
        <Button size="sm" variant="outline" onClick={run} disabled={busy}>
          {busy ? "A verificar…" : "Verificar"}
        </Button>
      </div>
      {error && <p className="mt-2 text-sm text-destructive">{error}</p>}
      {check && (
        <div className="mt-3 space-y-1 text-sm">
          <p className={cn("flex items-center gap-1.5", check.ok ? "text-emerald-700" : "text-destructive")}>
            {check.ok ? <CheckCircle2 className="size-4" /> : <X className="size-4" />}
            {check.ok ? "Tudo íntegro" : "Foram encontrados problemas"} · {check.checked.toLocaleString("pt-PT")} execuções verificadas
            {check.open > 0 && ` · ${check.open} ainda a correr ou à espera`}
          </p>
          {check.deleted > 0 && <p className="text-xs text-destructive">{check.deleted} execuções apagadas</p>}
          {check.changed.map((c) => (
            <p key={c.id} className="text-xs text-destructive">
              Execução {c.id} alterada depois de terminar: {c.fields.join(", ")}
            </p>
          ))}
        </div>
      )}
    </div>
  );
}
