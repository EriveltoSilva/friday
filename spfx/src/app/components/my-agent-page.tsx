/**
 * O meu agente (#/meu-agente): what the BAIO can reach on my behalf, and only I change it (the
 * agent has no tool to switch anything on or off).
 *
 *   Microsoft 365   read with my own Entra session (the permissions the administrator
 *                   approved); on/off for the agent and the brief
 *   Procedimentos   on/off (skills_off): a switched-off one is kept but never followed
 *
 * The web app's other accounts (Google, keys), channels and MCP servers need a server: they
 * come later, through Power Automate.
 */

import { Plug, Sparkles } from "lucide-react";
import { useEffect, useState } from "react";

import type { UserSettings } from "../../api/types";
import { messageOf } from "../../core/errors";
import type { Skill } from "../../skills/repository";
import { Link } from "../lib/router";
import { useApp } from "./app-shell";
import { PageFrame } from "./page-frame";
import { Section, Switch, Toggle } from "./settings-parts";

export function MyAgentPage() {
  const { api } = useApp();
  const [settings, setSettings] = useState<UserSettings | null>(null);
  const [error, setError] = useState("");

  useEffect(() => {
    api.getSettings().then(setSettings, (e) => setError(messageOf(e)));
  }, [api]);

  async function change(body: Partial<UserSettings>) {
    setError("");
    try {
      setSettings(await api.patchSettings(body));
    } catch (e) {
      setError(messageOf(e));
    }
  }

  return (
    <PageFrame title="O meu agente">
      {error && <p className="mb-4 text-sm text-destructive">{error}</p>}
      {settings && (
        <div className="space-y-10">
          <Section title="As minhas contas">
            <Microsoft365 on={settings.m365} change={change} />
          </Section>
          <Section title="Procedimentos">
            <Procedures off={settings.skills_off} change={change} />
          </Section>
          <Section title="Canais e outras ligações">
            <p className="text-xs text-muted-foreground">
              Teams, email, outras contas e servidores MCP precisam de um servidor que trabalhe quando esta página está fechada: vêm
              depois, com o Power Automate.
            </p>
          </Section>
        </div>
      )}
    </PageFrame>
  );
}

function Microsoft365({ on, change }: { on: boolean; change: (body: Partial<UserSettings>) => Promise<void> }) {
  const { api } = useApp();
  const [problem, setProblem] = useState<string | null>(null); // null: checking

  useEffect(() => {
    let live = true;
    void api.checkM365().then((p) => live && setProblem(p));
    return () => {
      live = false;
    };
  }, [api]);

  const status = problem === null ? "a verificar…" : problem ? problem : "ligado com a tua conta do banco";
  return (
    <div className="rounded-lg border px-3 py-2 text-sm">
      <div className="flex items-start gap-3">
        <Plug className="mt-0.5 size-4 shrink-0 text-brand" />
        <div className="min-w-0 flex-1">
          <div className="font-medium">Microsoft 365</div>
          <div className="text-xs text-muted-foreground">email, agenda, tarefas (To Do) e ficheiros</div>
          <div className={problem ? "text-xs text-destructive" : "text-xs text-muted-foreground"}>{status}</div>
        </div>
        <Switch label="Microsoft 365" checked={on} onChange={(m365) => void change({ m365 })} />
      </div>
      <p className="mt-2 text-xs text-muted-foreground">
        Ler é livre; mudar algo na conta (um rascunho, aceitar uma reunião, fechar uma tarefa) pede sempre o teu sim. Desligado, nem
        o agente nem o resumo do dia leem a tua conta.
      </p>
    </div>
  );
}

function Procedures({ off, change }: { off: string[]; change: (body: Partial<UserSettings>) => Promise<void> }) {
  const { api } = useApp();
  const [skills, setSkills] = useState<Skill[] | null>(null);

  useEffect(() => {
    void Promise.all([api.listSkills("personal").catch(() => []), api.listSkills("org").catch(() => [])]).then(([mine, org]) => {
      const slugs = new Set(mine.map((k) => k.slug));
      setSkills([...mine, ...org.filter((k) => !slugs.has(k.slug))].filter((k) => k.status === "active"));
    });
  }, [api]);

  const toggle = (slug: string, on: boolean): void => {
    void change({ skills_off: on ? off.filter((s) => s !== slug) : [...off, slug] });
  };

  if (!skills) return null;
  if (!skills.length) return <p className="text-xs text-muted-foreground">Ainda nenhum.</p>;
  return (
    <div className="space-y-4">
      <p className="text-xs text-muted-foreground">
        <Sparkles className="mr-1 inline size-3.5" />
        Os que o BAIO segue quando um pedido se encaixa. Desligado fica guardado, mas não é usado. Ver e editar em{" "}
        <Link href="/procedimentos" className="underline">
          Procedimentos
        </Link>
        .
      </p>
      {skills.map((k) => (
        <Toggle
          key={`${k.scope}-${k.id}`}
          label={`${k.name}${k.scope === "org" ? " · da organização" : ""}`}
          detail={k.description}
          checked={!off.includes(k.slug)}
          onChange={(on) => toggle(k.slug, on)}
        />
      ))}
    </div>
  );
}
