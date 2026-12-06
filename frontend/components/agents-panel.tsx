"use client";

/**
 * The background agents of a conversation: one line each, with its state and what it
 * is doing; the yes or no it waits for; stop; and, open, its report and files.
 *
 * It asks the backend every few seconds while one works (every half minute
 * otherwise). When one ends or stops to ask, `onChange` lets the conversation load
 * the news the backend posts there, and the voice say it.
 */

import { Bot, Check, ChevronDown, Download, Eye, FileText, Loader2, Square, X } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";

import { Markdown } from "@/components/markdown";
import { isPage, PagePreview } from "@/components/page-preview";
import { Button } from "@/components/ui/button";
import { type Agent, type AgentDetail, ApiError, api, download, post } from "@/lib/api";

export const KIND: Record<string, string> = {
  scout: "pesquisa",
  builder: "construtor",
  writer: "escritor",
  reviewer: "revisor",
  tidier: "arrumador",
  operator: "operador do PC",
};
const STATUS: Record<Agent["status"], string> = {
  queued: "na fila",
  running: "a trabalhar",
  waiting: "à espera do teu sim",
  done: "acabou",
  failed: "falhou",
  stopped: "parado",
};
const ACTIVE = new Set(["queued", "running", "waiting"]);

export function AgentsPanel({
  chatId,
  version,
  onChange,
}: {
  chatId: string;
  version: number; // the conversation changed (an answer may have sent an agent): look again
  onChange: (agent: Agent) => void;
}) {
  const [{ agents, at }, setFound] = useState<{ agents: Agent[]; at: number }>({ agents: [], at: 0 });
  const seen = useRef(new Map<string, string>()); // id -> status, to notice changes
  const loaded = useRef(false); // after the first look, a new agent that already ended is news
  const working = agents.some((a) => ACTIVE.has(a.status));

  const load = useCallback(
    () =>
      api<Agent[]>(`/agents?chat_id=${chatId}`).then(
        (found) => {
          for (const a of found) {
            const before = seen.current.get(a.id);
            const news = !before && loaded.current && !["queued", "running"].includes(a.status);
            if ((before && before !== a.status) || news) onChange(a);
            seen.current.set(a.id, a.status);
          }
          loaded.current = true;
          setFound({ agents: found, at: Date.now() });
        },
        () => {}, // the next poll tries again
      ),
    [chatId, onChange],
  );

  useEffect(() => {
    void load();
  }, [load, version]);
  useEffect(() => {
    const timer = window.setInterval(() => void load(), working ? 3_000 : 30_000);
    return () => window.clearInterval(timer);
  }, [load, working]);

  // recent ones only: the active, and those that ended in the last day
  const recent = agents.filter(
    (a) => ACTIVE.has(a.status) || at - new Date(a.ended_at ?? a.created_at).getTime() < 86_400_000,
  );
  if (!recent.length) return null;
  return (
    <div className="mb-3 space-y-1.5">
      {recent.map((a) => (
        <AgentRow key={a.id} agent={a} onChanged={() => void load()} />
      ))}
    </div>
  );
}

function AgentRow({ agent, onChanged }: { agent: Agent; onChanged: () => void }) {
  const [open, setOpen] = useState(false);
  const [detail, setDetail] = useState<AgentDetail | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [shown, setShown] = useState<string | null>(null); // a page in the safe preview
  const active = ACTIVE.has(agent.status);

  useEffect(() => {
    if (open) void api<AgentDetail>(`/agents/${agent.id}`).then(setDetail, () => {});
  }, [open, agent.id, agent.status]);

  async function act(path: string, body: unknown = {}) {
    setBusy(true);
    setError("");
    try {
      await post(`/agents/${agent.id}/${path}`, body);
      onChanged();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }

  const fileName = (path: string) => path.split("/").pop() || path;
  return (
    <div className="rounded-xl border bg-card text-sm">
      <div className="flex items-center gap-2 px-3 py-2">
        {agent.status === "running" || agent.status === "queued" ? (
          <Loader2 className="size-4 shrink-0 animate-spin text-brand" />
        ) : (
          <Bot className={`size-4 shrink-0 ${agent.status === "failed" ? "text-destructive" : "text-brand"}`} />
        )}
        <button onClick={() => setOpen((o) => !o)} className="flex min-w-0 flex-1 items-center gap-2 text-left">
          <span className="truncate font-medium">{agent.title}</span>
          <span className="shrink-0 text-xs text-muted-foreground">
            {KIND[agent.kind] ?? agent.kind} · {STATUS[agent.status]}
          </span>
          <ChevronDown className={`ml-auto size-4 shrink-0 transition ${open ? "rotate-180" : ""}`} />
        </button>
        {agent.status === "waiting" && (
          <>
            <Button size="sm" disabled={busy} onClick={() => void act("answer", { approve: true })}>
              <Check className="size-3.5" /> Sim
            </Button>
            <Button size="sm" variant="outline" disabled={busy} onClick={() => void act("answer", { approve: false })}>
              <X className="size-3.5" /> Não
            </Button>
          </>
        )}
        {active && (
          <Button size="sm" variant="ghost" disabled={busy} onClick={() => void act("stop")} title="Parar o agente">
            <Square className="size-3.5" />
          </Button>
        )}
      </div>
      {(active || error) && (
        <p className="truncate px-3 pb-2 text-xs text-muted-foreground">
          {error ? <span className="text-destructive">{error}</span> : agent.pending?.label ?? agent.progress}
        </p>
      )}
      {open && (
        <div className="space-y-3 border-t px-3 py-3">
          {agent.error && <p className="text-xs text-destructive">{agent.error}</p>}
          {detail?.report ? (
            <Markdown content={detail.report} />
          ) : (
            <p className="text-xs text-muted-foreground">{active ? "Ainda a trabalhar..." : "Sem relatório."}</p>
          )}
          {agent.files.length > 0 && (
            <div className="space-y-1">
              {agent.files.map((f) => (
                <div key={f.path} className="flex items-center gap-2 rounded-md px-2 py-1 hover:bg-accent">
                  <FileText className="size-3.5 shrink-0" />
                  <span className="truncate">{f.path}</span>
                  {isPage(f.path) && (
                    <button onClick={() => setShown(f.path)} title="Ver a página" className="ml-auto">
                      <Eye className="size-3.5 text-muted-foreground" />
                    </button>
                  )}
                  <button
                    onClick={() => void download(`/agents/${agent.id}/files/${f.path}`, fileName(f.path))}
                    title="Descarregar"
                    className={isPage(f.path) ? "" : "ml-auto"}
                  >
                    <Download className="size-3.5 text-muted-foreground" />
                  </button>
                </div>
              ))}
              {shown && (
                <PagePreview
                  path={`/agents/${agent.id}/files/${shown}`}
                  name={fileName(shown)}
                  onClose={() => setShown(null)}
                />
              )}
              {agent.files.length > 1 && (
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() => void download(`/agents/${agent.id}/zip`, `agente-${agent.id.slice(0, 8)}.zip`)}
                >
                  <Download className="size-3.5" /> Tudo (ZIP)
                </Button>
              )}
            </div>
          )}
          <p className="text-xs text-muted-foreground">
            {agent.steps} passos · {agent.tokens.toLocaleString("pt-PT")} tokens
          </p>
        </div>
      )}
    </div>
  );
}
