/**
 * The dock of background agents on the desktop: one line each (state, what it does),
 * the yes or no it waits for, stop; open, its report and files to download. It asks
 * the backend every few seconds while one works, every half minute otherwise, and
 * says (a toast) when one ends or stops to ask. The session header is added by the
 * Electron main process.
 */

import { useCallback, useEffect, useRef, useState } from "react";
import { API_BASE } from "@/lib/stage/api";

interface Agent {
  id: string;
  kind: string;
  title: string;
  status: "queued" | "running" | "waiting" | "done" | "failed" | "stopped";
  progress: string;
  pending: { label: string } | null;
  files: { path: string; bytes: number }[];
  error: string | null;
  created_at: string;
  ended_at: string | null;
}

const STATUS: Record<Agent["status"], string> = {
  queued: "na fila",
  running: "a trabalhar",
  waiting: "à espera do teu sim",
  done: "acabou",
  failed: "falhou",
  stopped: "parado",
};
const ACTIVE = new Set(["queued", "running", "waiting"]);
const DAY_MS = 86_400_000;

async function post(path: string, body: unknown = {}): Promise<void> {
  const res = await fetch(API_BASE + path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!res.ok) throw new Error(((await res.json().catch(() => null)) as { detail?: string } | null)?.detail ?? `HTTP ${res.status}`);
}

async function download(path: string, name: string): Promise<void> {
  const res = await fetch(API_BASE + path);
  if (!res.ok) return;
  const url = URL.createObjectURL(await res.blob());
  Object.assign(document.createElement("a"), { href: url, download: name }).click();
  URL.revokeObjectURL(url);
}

export function AgentsDock({
  onToast,
  onNote,
}: {
  onToast: (message: string) => void;
  onNote?: (text: string) => void; // the voice says it, when a conversation is on
}) {
  const [found, setFound] = useState<{ agents: Agent[]; at: number }>({ agents: [], at: 0 });
  const [open, setOpen] = useState<string | null>(null);
  const [report, setReport] = useState("");
  const seen = useRef(new Map<string, string>());
  const toast = useRef(onToast); // the stage passes new functions on every render
  const note = useRef(onNote);
  useEffect(() => {
    toast.current = onToast;
    note.current = onNote;
  }, [onToast, onNote]);
  const working = found.agents.some((a) => ACTIVE.has(a.status));

  const load = useCallback(
    () =>
      fetch(`${API_BASE}/agents`, { cache: "no-store" })
        .then((r) => (r.ok ? (r.json() as Promise<Agent[]>) : Promise.reject(new Error(String(r.status)))))
        .then(
          (agents) => {
            for (const a of agents) {
              const before = seen.current.get(a.id);
              if (before && before !== a.status && (a.status === "done" || a.status === "waiting" || a.status === "failed")) {
                toast.current(`agente «${a.title}»: ${STATUS[a.status]}`);
                note.current?.(
                  a.status === "waiting"
                    ? `O agente «${a.title}» precisa do sim do utilizador para: ${a.pending?.label ?? "uma ação"}. Diz-lho numa frase.`
                    : `O agente «${a.title}» ${STATUS[a.status]}: diz-lho numa frase.`,
                );
              }
              seen.current.set(a.id, a.status);
            }
            setFound({ agents, at: Date.now() });
          },
          () => {}, // no backend or no session: the dock stays empty
        ),
    [],
  );

  useEffect(() => {
    void load();
    const timer = window.setInterval(() => void load(), working ? 4_000 : 30_000);
    return () => window.clearInterval(timer);
  }, [load, working]);

  useEffect(() => {
    if (!open) return;
    void fetch(`${API_BASE}/agents/${open}`)
      .then((r) => (r.ok ? (r.json() as Promise<{ report: string }>) : { report: "" }))
      .then((d) => setReport(d.report), () => setReport(""));
  }, [open, found]);

  const act = (a: Agent, path: string, body?: unknown) =>
    void post(`/agents/${a.id}/${path}`, body).then(load, (e: Error) => toast.current(e.message));

  const shown = found.agents.filter(
    (a) => ACTIVE.has(a.status) || found.at - new Date(a.ended_at ?? a.created_at).getTime() < DAY_MS,
  );
  if (!shown.length) return null;
  return (
    <div className="agents-dock" role="region" aria-label="Agentes em segundo plano">
      {shown.slice(0, 6).map((a) => (
        <div key={a.id} className={`agent ${a.status}`}>
          <div className="agent-line">
            <button type="button" className="agent-title" onClick={() => setOpen(open === a.id ? null : a.id)}>
              <span className="dot" />
              {a.title}
              <small>{STATUS[a.status]}</small>
            </button>
            {a.status === "waiting" && (
              <>
                <button type="button" onClick={() => act(a, "answer", { approve: true })}>sim</button>
                <button type="button" onClick={() => act(a, "answer", { approve: false })}>não</button>
              </>
            )}
            {ACTIVE.has(a.status) && (
              <button type="button" onClick={() => act(a, "stop")} aria-label="Parar o agente">
                ■
              </button>
            )}
          </div>
          {ACTIVE.has(a.status) && <small className="agent-progress">{a.pending?.label ?? a.progress}</small>}
          {open === a.id && (
            <div className="agent-open">
              {a.error && <p className="error">{a.error}</p>}
              <p className="report">{report || (ACTIVE.has(a.status) ? "ainda a trabalhar…" : "sem relatório")}</p>
              {a.files.map((f) => (
                <button
                  type="button"
                  key={f.path}
                  className="file"
                  onClick={() => void download(`/agents/${a.id}/files/${f.path}`, f.path.split("/").pop() ?? f.path)}
                >
                  ⤓ {f.path}
                </button>
              ))}
            </div>
          )}
        </div>
      ))}
    </div>
  );
}
