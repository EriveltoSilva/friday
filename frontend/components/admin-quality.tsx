"use client";

/**
 * Administração → Qualidade: how the agent does (GET /admin/quality): per tool, its errors and
 * refusals; per model, how its runs ended and the users' 👍/👎. The latest runs, each opened as
 * a timeline of its model and tool calls (arguments redacted by the server). And the audit
 * chain checked (GET /admin/quality/audit): every link sealed, nothing changed or missing.
 */

import { CheckCircle2, ShieldAlert, ShieldCheck, ThumbsDown, ThumbsUp, X } from "lucide-react";
import { useEffect, useState } from "react";

import { Button } from "@/components/ui/button";
import { api, type AuditCheck, type QualityStats, type RunDetail, type RunSummary } from "@/lib/api";
import { cn } from "@/lib/utils";

const RANGES = [7, 30, 90] as const;
const OUTCOMES: Record<string, string> = { ok: "Concluída", error: "Falhou", limit: "Limite", cancelled: "Cancelada" };
const pct = (n: number) => `${Math.round(n * 100)}%`;
const secs = (ms: number | null | undefined) => (ms == null ? "—" : `${(ms / 1000).toFixed(1)} s`);
const when = (iso: string) => new Date(iso).toLocaleString("pt-PT", { dateStyle: "short", timeStyle: "short" });
const errorText = (e: unknown) => (e instanceof Error ? e.message : String(e));

export function AdminQuality() {
  const [days, setDays] = useState<(typeof RANGES)[number]>(30);
  const [stats, setStats] = useState<QualityStats | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    let live = true;
    api<QualityStats>(`/admin/quality?days=${days}`).then(
      (r) => live && (setStats(r), setError("")),
      (e) => live && setError(errorText(e)),
    );
    return () => {
      live = false;
    };
  }, [days]);

  return (
    <div className="space-y-8">
      <div className="flex items-center justify-between gap-3">
        <p className="text-sm text-muted-foreground">Como correm as execuções do agente e o que os utilizadores acham das respostas.</p>
        <select
          className="rounded-md border border-input bg-transparent px-2 py-1 text-sm"
          value={days}
          aria-label="Período"
          onChange={(e) => setDays(Number(e.target.value) as (typeof RANGES)[number])}
        >
          {RANGES.map((d) => (
            <option key={d} value={d}>
              Últimos {d} dias
            </option>
          ))}
        </select>
      </div>
      {error && <p className="text-sm text-destructive">{error}</p>}
      {stats && (
        <>
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            <Stat label="Execuções" value={stats.runs.toLocaleString("pt-PT")} />
            <Stat label="Avaliadas" value={stats.rated.toLocaleString("pt-PT")} />
            <Stat label="👍 / 👎" value={`${stats.up} / ${stats.down}`} />
            <Stat label="Satisfação" value={stats.satisfaction == null ? "—" : pct(stats.satisfaction)} />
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

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-xl border border-border px-4 py-3">
      <div className="text-xs text-muted-foreground">{label}</div>
      <div className="mt-1 text-base font-medium tabular-nums">{value}</div>
    </div>
  );
}

function Table({ title, head, children }: { title: string; head: string[]; children: React.ReactNode }) {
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

const cell = "px-4 py-2 text-right tabular-nums whitespace-nowrap";

function Models({ stats }: { stats: QualityStats }) {
  if (!stats.models.length) return <p className="text-sm text-muted-foreground">Ainda não há execuções neste período.</p>;
  return (
    <Table title="Por modelo" head={["Modelo", "Execuções", "Concluídas", "Falhas", "Limites", "👍 / 👎", "1.ª palavra", "Duração", "Tokens"]}>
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
          <td className={cell}>{secs(m.first_ms)}</td>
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
          <td className={cn(cell, t.error_rate >= 0.2 && "text-destructive", t.error_rate >= 0.05 && t.error_rate < 0.2 && "text-amber-600 dark:text-amber-400")}>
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
  const [outcome, setOutcome] = useState("");
  const [rating, setRating] = useState("");
  const [runs, setRuns] = useState<RunSummary[] | null>(null);
  const [open, setOpen] = useState<string | null>(null);

  useEffect(() => {
    let live = true;
    const q = new URLSearchParams({ limit: "50" });
    if (outcome) q.set("outcome", outcome);
    if (rating) q.set("rating", rating);
    api<RunSummary[]>(`/admin/quality/runs?${q}`).then(
      (r) => live && setRuns(r),
      () => live && setRuns([]),
    );
    return () => {
      live = false;
    };
  }, [outcome, rating]);

  const select = "rounded-md border border-input bg-transparent px-2 py-1 text-sm";
  return (
    <div>
      <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-sm font-medium">Execuções recentes</h3>
        <div className="flex gap-2">
          <select className={select} value={outcome} aria-label="Resultado" onChange={(e) => setOutcome(e.target.value)}>
            <option value="">Todos os resultados</option>
            {Object.entries(OUTCOMES).map(([k, v]) => (
              <option key={k} value={k}>
                {v}
              </option>
            ))}
          </select>
          <select className={select} value={rating} aria-label="Avaliação" onChange={(e) => setRating(e.target.value)}>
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
                <span className="text-xs tabular-nums text-muted-foreground">
                  {r.tools} ferr. · {secs(r.duration_ms)}
                </span>
                <Outcome value={r.outcome} />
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

function Outcome({ value }: { value: string | null }) {
  return (
    <span
      className={cn(
        "w-20 shrink-0 rounded-full px-2 py-0.5 text-center text-xs",
        value === "ok" && "bg-emerald-500/10 text-emerald-700 dark:text-emerald-400",
        value === "error" && "bg-destructive/10 text-destructive",
        (value === "limit" || value === "cancelled") && "bg-amber-500/10 text-amber-700 dark:text-amber-400",
        !value && "bg-secondary text-muted-foreground",
      )}
    >
      {value ? (OUTCOMES[value] ?? value) : "A correr"}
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
  const [detail, setDetail] = useState<RunDetail | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    api<RunDetail>(`/admin/quality/runs/${id}`).then(setDetail, (e) => setError(errorText(e)));
  }, [id]);

  if (error) return <p className="px-4 pb-3 text-sm text-destructive">{error}</p>;
  if (!detail) return <p className="px-4 pb-3 text-sm text-muted-foreground">A carregar…</p>;
  const start = new Date(detail.events[0]?.at ?? detail.run.started_at).getTime();
  return (
    <div className="space-y-2 bg-secondary/20 px-4 py-3">
      <p className="flex items-center gap-1.5 text-xs text-muted-foreground">
        {detail.sealed ? <ShieldCheck className="size-3.5 text-emerald-600" /> : <ShieldAlert className="size-3.5 text-amber-600" />}
        {detail.sealed ? "Selada na auditoria, sem alterações" : "Não selada (a correr) ou alterada depois"}
        {" · "}
        {detail.run.steps} passos · {detail.run.tokens.toLocaleString("pt-PT")} tokens
      </p>
      {detail.error && <p className="text-xs text-destructive">{detail.error}</p>}
      <ol className="space-y-1">
        {detail.events.map((e, i) => (
          <li key={i} className="flex items-start gap-3 text-xs">
            <span className="w-14 shrink-0 text-right tabular-nums text-muted-foreground">
              +{((new Date(e.at).getTime() - start) / 1000).toFixed(1)} s
            </span>
            <span className={cn("w-12 shrink-0", e.kind === "model" ? "text-brand" : "text-foreground")}>
              {e.kind === "model" ? "modelo" : "ferram."}
            </span>
            <div className="min-w-0 flex-1">
              <span className="font-mono">{e.name}</span>{" "}
              <span className={cn(e.status !== "ok" && e.status !== "done" && "text-destructive")}>{e.status}</span>
              {e.ms != null && <span className="text-muted-foreground"> · {secs(e.ms)}</span>}
              {e.kind === "model" && (
                <span className="text-muted-foreground">
                  {" "}
                  · {e.tokens_in ?? 0} → {e.tokens_out ?? 0} tokens
                </span>
              )}
              {e.confirmed != null && <span className="text-muted-foreground"> · {e.confirmed ? "confirmada" : "sem confirmação"}</span>}
              {e.arguments && Object.keys(e.arguments).length > 0 && (
                <div className="truncate font-mono text-muted-foreground">{JSON.stringify(e.arguments)}</div>
              )}
              {e.error && <div className="text-destructive">{e.error}</div>}
            </div>
          </li>
        ))}
      </ol>
    </div>
  );
}

function Audit() {
  const [check, setCheck] = useState<AuditCheck | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const run = () => {
    setBusy(true);
    api<AuditCheck>("/admin/quality/audit")
      .then((r) => (setCheck(r), setError("")), (e) => setError(errorText(e)))
      .finally(() => setBusy(false));
  };

  return (
    <div className="rounded-xl border border-border p-4">
      <div className="flex items-center justify-between gap-3">
        <div>
          <h3 className="text-sm font-medium">Auditoria</h3>
          <p className="text-xs text-muted-foreground">
            Cada execução e cada ferramenta ficam seladas numa cadeia (HMAC). Verificar confirma que nada foi alterado ou apagado.
          </p>
        </div>
        <Button size="sm" variant="outline" onClick={run} disabled={busy}>
          {busy ? "A verificar…" : "Verificar"}
        </Button>
      </div>
      {error && <p className="mt-2 text-sm text-destructive">{error}</p>}
      {check && (
        <div className="mt-3 space-y-1 text-sm">
          <p className={cn("flex items-center gap-1.5", check.ok ? "text-emerald-700 dark:text-emerald-400" : "text-destructive")}>
            {check.ok ? <CheckCircle2 className="size-4" /> : <X className="size-4" />}
            {check.ok ? "Cadeia íntegra" : "Foram encontrados problemas"} · {check.entries.toLocaleString("pt-PT")} elos
            {check.deleted > 0 && ` · ${check.deleted} registos removidos com a conversa ou o utilizador`}
            {check.legacy > 0 && ` · ${check.legacy} registos anteriores à auditoria`}
          </p>
          {check.chain.map((p) => (
            <p key={`c${p.seq}${p.problem}`} className="text-xs text-destructive">
              Elo {p.seq}: {p.problem}
            </p>
          ))}
          {check.modified.map((m) => (
            <p key={`m${m.id}`} className="text-xs text-destructive">
              {m.kind === "run" ? "Execução" : "Ferramenta"} {m.id.slice(0, 8)} alterada depois de selada
            </p>
          ))}
          {check.unaudited.map((m) => (
            <p key={`u${m.id}`} className="text-xs text-amber-700 dark:text-amber-400">
              {m.kind === "run" ? "Execução" : "Ferramenta"} {m.id.slice(0, 8)} sem selo
            </p>
          ))}
        </div>
      )}
    </div>
  );
}
