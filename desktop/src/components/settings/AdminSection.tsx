/**
 * "Administração" in Definições, for administrators only (the server checks it too): the
 * same as the web's Uso and Qualidade tabs, in short. What the models cost and the budgets
 * (GET /admin/usage); how the agent does: per model and per tool, the 👍/👎, the latest
 * runs opened step by step (arguments redacted by the server), and the audit chain checked
 * (GET /admin/quality*). Users, the persona and the procedures are managed on the web.
 */

import { useCallback, useEffect, useState } from "react";
import { call } from "./AgentSection";

interface UsageRow {
  key: string;
  label: string;
  calls: number;
  cost: number;
  errors: number;
  month_cost: number;
  budget: number;
  over: "" | "near" | "over";
}
interface Usage {
  total: { calls: number; cost: number; errors: number; tokens_in: number; tokens_out: number };
  by_department: UsageRow[];
  by_user: UsageRow[];
  by_model: UsageRow[];
  warnings: string[];
}
interface Quality {
  runs: number;
  rated: number;
  up: number;
  down: number;
  satisfaction: number | null;
  models: { model: string; runs: number; ok: number; errors: number; up: number; down: number; avg_ms: number | null }[];
  tools: { tool: string; calls: number; errors: number; refused: number; error_rate: number; avg_ms: number | null }[];
}
interface Run {
  id: string;
  user: string;
  model: string;
  outcome: string | null;
  rating: number | null;
  tools: number;
  duration_ms: number | null;
  started_at: string;
}
interface RunDetail {
  sealed: boolean;
  error: string | null;
  events: { at: string; kind: "model" | "tool"; name: string; status: string; ms: number | null; error?: string | null }[];
}
interface Audit {
  ok: boolean;
  entries: number;
  chain: { seq: number; problem: string }[];
  modified: { kind: string; id: string }[];
  unaudited: { kind: string; id: string }[];
  deleted: number;
  legacy: number;
}

const usd = (n: number) => `${n.toFixed(2)} USD`;
const secs = (ms: number | null | undefined) => (ms == null ? "—" : `${(ms / 1000).toFixed(1)} s`);
const pct = (n: number) => `${Math.round(n * 100)}%`;
const OUTCOMES: Record<string, string> = { ok: "concluída", error: "falhou", limit: "limite", cancelled: "cancelada" };

export function AdminSection() {
  const [admin, setAdmin] = useState(false);
  const [days, setDays] = useState(30);
  const [usage, setUsage] = useState<Usage | null>(null);
  const [quality, setQuality] = useState<Quality | null>(null);
  const [runs, setRuns] = useState<Run[]>([]);
  const [open, setOpen] = useState<{ id: string; detail: RunDetail | null } | null>(null);
  const [audit, setAudit] = useState<Audit | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    void call<{ role: string }>("/auth/me").then((me) => setAdmin(me.role === "admin"), () => setAdmin(false));
  }, []);

  const load = useCallback(async () => {
    try {
      const [u, q, r] = await Promise.all([
        call<Usage>(`/admin/usage?days=${days}`),
        call<Quality>(`/admin/quality?days=${days}`),
        call<Run[]>("/admin/quality/runs?limit=15"),
      ]);
      setUsage(u);
      setQuality(q);
      setRuns(r);
      setError("");
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }, [days]);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- loaded when Definições opens (admins)
    if (admin) void load();
  }, [admin, load]);

  if (!admin) return null;

  const openRun = async (id: string) => {
    if (open?.id === id) return setOpen(null);
    setOpen({ id, detail: null });
    const detail = await call<RunDetail>(`/admin/quality/runs/${id}`).catch(() => null);
    setOpen({ id, detail });
  };

  return (
    <section className="admin">
      <h3>Administração</h3>
      <div className="row">
        <select value={days} aria-label="Período" onChange={(e) => setDays(Number(e.target.value))}>
          {[7, 30, 90].map((d) => (
            <option key={d} value={d}>
              últimos {d} dias
            </option>
          ))}
        </select>
      </div>
      {error && <p className="muted">{error}</p>}

      {usage && (
        <>
          <h4>Uso</h4>
          <p>
            {usd(usage.total.cost)} · {usage.total.calls.toLocaleString("pt-PT")} chamadas · {usage.total.errors} falhas
          </p>
          {usage.warnings.map((w) => (
            <p key={w} className="warn">
              ⚠ {w}
            </p>
          ))}
          <table>
            <tbody>
              {[...usage.by_department, ...usage.by_model].slice(0, 10).map((r) => (
                <tr key={`${r.key}${r.label}`}>
                  <td>{r.label}</td>
                  <td>{r.calls}</td>
                  <td className={r.over}>{r.budget > 0 ? `${usd(r.month_cost)} / ${usd(r.budget)}` : usd(r.cost)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}

      {quality && (
        <>
          <h4>Qualidade</h4>
          <p>
            {quality.runs} execuções · 👍 {quality.up} / 👎 {quality.down}
            {quality.satisfaction != null && ` · satisfação ${pct(quality.satisfaction)}`}
          </p>
          <table>
            <tbody>
              {quality.models.map((m) => (
                <tr key={m.model}>
                  <td>{m.model}</td>
                  <td>{m.runs ? pct(m.ok / m.runs) : "—"} ok</td>
                  <td>
                    👍{m.up} 👎{m.down}
                  </td>
                  <td>{secs(m.avg_ms)}</td>
                </tr>
              ))}
              {quality.tools.slice(0, 10).map((t) => (
                <tr key={t.tool}>
                  <td>
                    <code>{t.tool}</code>
                  </td>
                  <td>{t.calls}×</td>
                  <td className={t.error_rate >= 0.2 ? "over" : t.error_rate >= 0.05 ? "near" : ""}>{pct(t.error_rate)} falha</td>
                  <td>{secs(t.avg_ms)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <h4>Execuções recentes</h4>
          {runs.map((r) => (
            <div key={r.id}>
              <button type="button" className="run" aria-expanded={open?.id === r.id} onClick={() => void openRun(r.id)}>
                {new Date(r.started_at).toLocaleString("pt-PT", { dateStyle: "short", timeStyle: "short" })} · {r.user} ·{" "}
                {r.outcome ? OUTCOMES[r.outcome] ?? r.outcome : "a correr"} · {r.tools} ferr. · {secs(r.duration_ms)}
                {r.rating === 1 ? " · 👍" : r.rating === -1 ? " · 👎" : ""}
              </button>
              {open?.id === r.id && (
                <div className="timeline">
                  {!open.detail ? (
                    <small>a carregar…</small>
                  ) : (
                    <>
                      <small>{open.detail.sealed ? "selada na auditoria, sem alterações" : "não selada ou alterada"}</small>
                      {open.detail.error && <small className="over"> · {open.detail.error}</small>}
                      {open.detail.events.map((e, i) => (
                        <div key={i}>
                          <small>
                            {e.kind === "model" ? "modelo" : "ferramenta"} <code>{e.name}</code> {e.status} · {secs(e.ms)}
                            {e.error && ` · ${e.error}`}
                          </small>
                        </div>
                      ))}
                    </>
                  )}
                </div>
              )}
            </div>
          ))}
        </>
      )}

      <h4>Auditoria</h4>
      <div className="row">
        <button type="button" onClick={() => void call<Audit>("/admin/quality/audit").then(setAudit, (e: Error) => setError(e.message))}>
          Verificar a cadeia
        </button>
      </div>
      {audit && (
        <p className={audit.ok ? "" : "over"}>
          {audit.ok ? "✓ Cadeia íntegra" : "✗ Problemas encontrados"} · {audit.entries} elos
          {audit.deleted > 0 && ` · ${audit.deleted} removidos com a conversa ou o utilizador`}
          {audit.legacy > 0 && ` · ${audit.legacy} anteriores à auditoria`}
          {audit.chain.map((p) => ` · elo ${p.seq}: ${p.problem}`).join("")}
          {audit.modified.length > 0 && ` · ${audit.modified.length} alterados depois de selados`}
          {audit.unaudited.length > 0 && ` · ${audit.unaudited.length} sem selo`}
        </p>
      )}
    </section>
  );
}
