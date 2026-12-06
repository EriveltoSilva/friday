"use client";

/**
 * The agent for complex tasks (Settings): which coding agent the builder hands big work
 * to (Claude Code, Codex) and where it runs (my PC or the server). On the PC it is the
 * user's choice; on the server the administrator may turn it off (BAIO_ENGINES_ENABLED).
 */

import { useEffect, useState } from "react";

import { api, type Engines, type UserSettings } from "@/lib/api";
import { cn } from "@/lib/utils";

/**
 * Which coding agent the builder hands complex tasks to, and where it runs: on my PC
 * (Claude Code or Codex installed there, the desktop app connected; my own account) or on
 * the server (when the administrator set it up). Only what is available can be chosen.
 */
export function EngineChoice({
  settings,
  change,
}: {
  settings: UserSettings;
  change: (body: Partial<UserSettings>) => Promise<void>;
}) {
  const [found, setFound] = useState<Engines | null>(null);
  useEffect(() => {
    api<Engines>("/chats/engines").then(setFound, () =>
      setFound({
        names: { claude: "Claude Code", codex: "Codex" },
        pc: { online: false, name: null, engines: [] },
        server: [],
        server_enabled: true,
      }),
    );
  }, []);
  if (!found) return null;
  const at = (id: string) =>
    [
      found.pc.engines.includes(id) && "no teu PC",
      found.server.includes(id) && "no servidor",
    ].filter(Boolean) as string[];
  const any = found.pc.engines.length > 0 || found.server.length > 0;
  const which = [
    {
      id: "auto",
      name: "Automático",
      detail: "o primeiro disponível",
      ok: any,
    },
    ...Object.entries(found.names).map(([id, name]) => ({
      id,
      name,
      detail: at(id).length ? at(id).join(" e ") : "não disponível",
      ok: at(id).length > 0,
    })),
    {
      id: "none",
      name: "Nenhum",
      detail: "o BAIO faz tudo sozinho, na caixa de areia",
      ok: true,
    },
  ];
  const pcDetail = !found.pc.online
    ? "abre a app do BAIO no PC (emparelhado)"
    : found.pc.engines.length
      ? `${found.pc.name ?? "PC"}: ${found.pc.engines.map((e) => found.names[e]).join(", ")}`
      : `${found.pc.name ?? "PC"}: sem Claude Code nem Codex instalado`;
  const where = [
    {
      id: "auto",
      name: "O PC primeiro",
      detail: "no PC quando está ligado, senão no servidor",
      ok: any,
    },
    {
      id: "pc",
      name: "No meu PC",
      detail: pcDetail,
      ok: found.pc.engines.length > 0,
    },
    {
      id: "server",
      name: "No servidor",
      detail: !found.server_enabled
        ? "o administrador desativou esta funcionalidade no servidor"
        : found.server.length
          ? found.server.map((e) => found.names[e]).join(", ")
          : "não ativado neste servidor",
      ok: found.server.length > 0,
    },
  ];
  const off = settings.engine === "none";
  const wrong = [which, where].some(
    (list) =>
      list.find(
        (o) => o.id === settings[list === which ? "engine" : "engine_where"],
      )?.ok === false,
  );
  return (
    <div className="space-y-3">
      <p className="text-xs text-muted-foreground">
        Para programas e projetos maiores, o construtor pode entregar o trabalho
        a um agente de código. No teu PC, usa a tua conta do Claude Code ou do
        Codex e trabalha numa pasta autorizada; no servidor, trabalha isolado na
        pasta do agente. Pede sempre o teu sim antes de correr.
      </p>
      {!any && (
        <p
          role="alert"
          className="rounded-lg border border-amber-500/40 bg-amber-500/10 px-3 py-2 text-xs"
        >
          Não há nenhum agente de código disponível: nem no teu PC (instala o
          Claude Code ou o Codex e abre a app do BAIO) nem no servidor
          {found.server_enabled ? "" : " (o administrador desativou-o)"}. O BAIO
          faz o trabalho sozinho.
        </p>
      )}
      {any && wrong && !off && (
        <p role="alert" className="text-xs text-destructive">
          O que escolheste não está disponível agora: escolhe outro.
        </p>
      )}
      <Choices
        label="Qual"
        name="engine"
        options={which}
        value={settings.engine}
        onChange={(engine) =>
          void change({ engine: engine as UserSettings["engine"] })
        }
      />
      {!off && (
        <Choices
          label="Onde"
          name="engine_where"
          options={where}
          value={settings.engine_where}
          onChange={(w) =>
            void change({ engine_where: w as UserSettings["engine_where"] })
          }
        />
      )}
    </div>
  );
}

function Choices({
  label,
  name,
  options,
  value,
  onChange,
}: {
  label: string;
  name: string;
  options: { id: string; name: string; detail: string; ok: boolean }[];
  value: string;
  onChange: (id: string) => void;
}) {
  return (
    <div role="radiogroup" aria-label={label} className="grid gap-2">
      <div className="text-xs font-medium text-muted-foreground">{label}</div>
      {options.map((o) => (
        <label
          key={o.id}
          className={cn(
            "flex items-center gap-3 rounded-lg border px-3 py-2 text-sm",
            o.ok ? "cursor-pointer" : "cursor-not-allowed opacity-60",
            value === o.id && "border-brand",
          )}
        >
          <input
            type="radio"
            name={name}
            value={o.id}
            checked={value === o.id}
            disabled={!o.ok}
            onChange={() => onChange(o.id)}
          />
          <span className="flex-1">{o.name}</span>
          <span className="text-right text-xs text-muted-foreground">
            {o.detail}
          </span>
        </label>
      ))}
    </div>
  );
}
