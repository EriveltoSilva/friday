"use client";

/**
 * The settings of the BAIO's work: background agents (only when I ask, or also on its
 * own; the effort of each member of the crew), routines (the morning brief and the
 * scheduled jobs, made by asking the agent), the agent for complex tasks (Claude Code or
 * Codex, when installed on the server) and connections to my apps (MCP, also
 * added by asking): see them, switch them off, delete them.
 */

import { Pause, Play, Trash2, Zap } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";

import { KIND } from "@/components/agents-panel";
import { Section, Toggle } from "@/components/settings-parts";
import { Button } from "@/components/ui/button";
import { ConfirmButton } from "@/components/ui/confirm";
import { ApiError, api, type Engine, type Model, patch, post, remove, type ScheduledJob, type UserSettings } from "@/lib/api";
import { cn } from "@/lib/utils";

const MEMBERS = ["scout", "builder", "writer", "reviewer", "tidier", "operator"];
const EFFORT: Record<string, string> = { low: "rápido", medium: "normal", high: "a fundo" };

interface Connection {
  id: string;
  name: string;
  url: string;
  enabled: boolean;
  has_key: boolean;
  tools: { name: string }[];
  last_error: string | null;
}

export function WorkSettings({
  settings,
  change,
}: {
  settings: UserSettings;
  change: (body: Partial<UserSettings>) => Promise<void>;
}) {
  return (
    <>
      <Section title="Agentes em segundo plano">
        <Toggle
          label="Entregar trabalho longo sozinho"
          detail="Desligado, o BAIO só usa agentes quando lhe pedes. Ligado, também entrega a agentes o trabalho longo ou que se separa bem, e diz-te. No máximo 3 ao mesmo tempo."
          checked={settings.delegate === "auto"}
          onChange={(auto) => void change({ delegate: auto ? "auto" : "ask" })}
        />
        <CrewChoices settings={settings} change={change} />
      </Section>

      <Section title="Agente para tarefas complexas">
        <EngineChoice settings={settings} change={change} />
      </Section>

      <Section title="Rotinas">
        <Toggle
          label="Resumo da manhã"
          detail="Na primeira conversa do dia, o BAIO começa com as notícias dos agentes por ler e as tarefas de hoje."
          checked={settings.morning_brief}
          onChange={(morning_brief) => void change({ morning_brief })}
        />
        <ScheduledJobs />
      </Section>

      <Section title="Ligações">
        <Connections />
      </Section>
    </>
  );
}

/** Each member of the crew: its model (the conversation's when not chosen) and effort. */
function CrewChoices({
  settings,
  change,
}: {
  settings: UserSettings;
  change: (body: Partial<UserSettings>) => Promise<void>;
}) {
  const [models, setModels] = useState<Model[]>([]);
  useEffect(() => {
    api<Model[]>("/chats/models").then(setModels, () => {});
  }, []);
  // the latest choices, so two quick changes don't undo each other while one is saving
  const crew = useRef(settings.crew);
  useEffect(() => {
    crew.current = settings.crew;
  }, [settings.crew]);
  const choose = (kind: string, choice: Partial<UserSettings["crew"][string]>) => {
    const was = crew.current[kind] ?? { model: null, effort: null };
    crew.current = { ...crew.current, [kind]: { ...was, ...choice } };
    void change({ crew: crew.current });
  };
  const select = "rounded-md border bg-background px-2 py-1 text-xs";
  return (
    <div className="mt-4 grid gap-2">
      {MEMBERS.map((kind) => (
        <div key={kind} className="flex items-center gap-2 rounded-lg border px-3 py-2 text-sm">
          <span className="flex-1">{KIND[kind]}</span>
          <select
            aria-label={`Modelo do ${KIND[kind]}`}
            className={select}
            value={settings.crew[kind]?.model ?? ""}
            onChange={(e) => choose(kind, { model: e.target.value || null })}
          >
            <option value="">modelo da conversa</option>
            {models
              .filter((m) => m.available)
              .map((m) => (
                <option key={m.id} value={m.id}>
                  {m.name}
                </option>
              ))}
          </select>
          <select
            aria-label={`Esforço do ${KIND[kind]}`}
            className={select}
            value={settings.crew[kind]?.effort ?? ""}
            onChange={(e) => choose(kind, { effort: (e.target.value || null) as UserSettings["crew"][string]["effort"] })}
          >
            <option value="">esforço habitual</option>
            {Object.entries(EFFORT).map(([id, label]) => (
              <option key={id} value={id}>
                {label}
              </option>
            ))}
          </select>
        </div>
      ))}
    </div>
  );
}

/** Which coding agent the builder hands complex tasks to; only the installed ones can be chosen. */
function EngineChoice({
  settings,
  change,
}: {
  settings: UserSettings;
  change: (body: Partial<UserSettings>) => Promise<void>;
}) {
  const [engines, setEngines] = useState<Engine[] | null>(null);
  useEffect(() => {
    api<Engine[]>("/chats/engines").then(setEngines, () => setEngines([]));
  }, []);
  if (!engines) return null;
  const known = engines.filter((e) => e.id === "claude" || e.id === "codex");
  const any = engines.some((e) => e.installed);
  const options = [
    { id: "auto", name: "Automático", detail: "o primeiro que estiver instalado", ok: any },
    ...known.map((e) => ({
      id: e.id,
      name: e.name,
      detail: e.installed ? "instalado" : "não instalado neste servidor",
      ok: e.installed,
    })),
    { id: "none", name: "Nenhum", detail: "o BAIO faz tudo sozinho, na caixa de areia", ok: true },
  ];
  const chosen = options.find((o) => o.id === settings.engine);
  return (
    <div className="space-y-2">
      <p className="text-xs text-muted-foreground">
        Para programas e projetos maiores, o construtor pode entregar o trabalho a um agente de código, que trabalha
        na pasta do agente. Pede sempre o teu sim antes de correr.
      </p>
      {!any && (
        <p role="alert" className="rounded-lg border border-amber-500/40 bg-amber-500/10 px-3 py-2 text-xs">
          Não há nenhum agente de código instalado neste servidor (nem o Claude Code nem o Codex). O BAIO faz o
          trabalho sozinho; o administrador pode instalar um.
        </p>
      )}
      {chosen && !chosen.ok && any && (
        <p role="alert" className="text-xs text-destructive">
          O que escolheste não está instalado: escolhe outro.
        </p>
      )}
      <div role="radiogroup" aria-label="Agente para tarefas complexas" className="grid gap-2">
        {options.map((o) => (
          <label
            key={o.id}
            className={cn(
              "flex items-center gap-3 rounded-lg border px-3 py-2 text-sm",
              o.ok ? "cursor-pointer" : "cursor-not-allowed opacity-60",
              settings.engine === o.id && "border-brand",
            )}
          >
            <input
              type="radio"
              name="engine"
              value={o.id}
              checked={settings.engine === o.id}
              disabled={!o.ok}
              onChange={() => void change({ engine: o.id as UserSettings["engine"] })}
            />
            <span className="flex-1">{o.name}</span>
            <span className="text-xs text-muted-foreground">{o.detail}</span>
          </label>
        ))}
      </div>
    </div>
  );
}

function ScheduledJobs() {
  const [jobs, setJobs] = useState<ScheduledJob[] | null>(null);
  const [error, setError] = useState("");
  const load = useCallback(() => api<ScheduledJob[]>("/scheduled-jobs").then(setJobs, () => setJobs([])), []);
  useEffect(() => {
    void load();
  }, [load]);

  async function act(fn: () => Promise<unknown>) {
    setError("");
    try {
      await fn();
      await load();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : String(e));
    }
  }

  if (!jobs) return null;
  return (
    <div className="mt-4 space-y-2">
      {error && <p className="text-xs text-destructive">{error}</p>}
      {!jobs.length && (
        <p className="text-xs text-muted-foreground">
          Sem tarefas agendadas. Pede ao BAIO, por exemplo: «todos os dias úteis às 8, resume as notícias do setor».
        </p>
      )}
      {jobs.map((j) => (
        <div key={j.id} className="flex items-start gap-3 rounded-lg border px-3 py-2 text-sm">
          <div className="min-w-0 flex-1">
            <div className={cn("font-medium", j.paused && "text-muted-foreground")}>{j.title}</div>
            <div className="text-xs text-muted-foreground">
              {j.when}
              {j.paused ? " · em pausa" : j.next_run_at ? ` · próxima: ${new Date(j.next_run_at).toLocaleString("pt-PT")}` : ""}
            </div>
            {j.last_status && (
              <div className={cn("text-xs", j.last_error ? "text-destructive" : "text-muted-foreground")}>
                Última: {j.last_error ?? j.last_status}
              </div>
            )}
          </div>
          <Button size="sm" variant="ghost" title="Correr já" onClick={() => void act(() => post(`/scheduled-jobs/${j.id}/run`, {}))}>
            <Zap className="size-3.5" />
          </Button>
          <Button
            size="sm"
            variant="ghost"
            title={j.paused ? "Retomar" : "Pausar"}
            onClick={() => void act(() => patch(`/scheduled-jobs/${j.id}`, { paused: !j.paused }))}
          >
            {j.paused ? <Play className="size-3.5" /> : <Pause className="size-3.5" />}
          </Button>
          <DeleteButton onConfirm={() => void act(() => remove(`/scheduled-jobs/${j.id}`))} />
        </div>
      ))}
    </div>
  );
}

function Connections() {
  const [items, setItems] = useState<Connection[] | null>(null);
  const load = useCallback(() => api<Connection[]>("/connections").then(setItems, () => setItems([])), []);
  useEffect(() => {
    void load();
  }, [load]);
  if (!items) return null;
  if (!items.length)
    return (
      <p className="text-xs text-muted-foreground">
        Sem ligações. Pede ao BAIO para ligar uma app tua pelo seu servidor MCP (Linear, Notion, GitHub…); ler é livre,
        agir pede sempre o teu sim.
      </p>
    );
  return (
    <div className="space-y-2">
      {items.map((c) => (
        <div key={c.id} className="flex items-start gap-3 rounded-lg border px-3 py-2 text-sm">
          <div className="min-w-0 flex-1">
            <div className="font-medium">{c.name}</div>
            <div className="truncate text-xs text-muted-foreground">
              {c.url} · {c.tools.length} ferramentas{c.has_key ? " · com chave" : ""}
            </div>
            {c.last_error && <div className="text-xs text-destructive">{c.last_error}</div>}
          </div>
          <Toggle
            label={c.enabled ? "Ligada" : "Desligada"}
            detail=""
            checked={c.enabled}
            onChange={(enabled) => void patch(`/connections/${c.id}`, { enabled }).then(load)}
          />
          <DeleteButton onConfirm={() => void remove(`/connections/${c.id}`).then(load)} />
        </div>
      ))}
    </div>
  );
}
function DeleteButton({ onConfirm }: { onConfirm: () => void }) {
  return (
    <ConfirmButton size="sm" variant="ghost" title="Apagar" onConfirm={onConfirm}>
      <Trash2 className="size-3.5" />
    </ConfirmButton>
  );
}
