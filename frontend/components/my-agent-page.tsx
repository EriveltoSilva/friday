"use client";

/**
 * O meu agente (/meu-agente): what the BAIO can reach on my behalf, and only I change it
 * (the agent has no tool to connect or disconnect anything).
 *
 *   Contas       Microsoft 365, Google… (OAuth: "Ligar" goes to the provider and comes back
 *                here with ?ligado=<name> or ?erro=...), or a key; on/off, "Ler agora",
 *                "Apagar tudo" (the account, what was read and its index)
 *   Canais           Teams, Telegram, WhatsApp, email: a code to send from there; a generic
 *                    webhook; on/off, the brief and alerts there or not, unlink
 *   Servidores MCP   add (name, address, key), on/off, delete
 *   Procedimentos    on/off (skills_off): a switched-off one is kept but never used
 */

import { Plug, RefreshCw, Server, Sparkles } from "lucide-react";
import { useCallback, useEffect, useState } from "react";

import { PageFrame } from "@/components/page-frame";
import { Channels } from "@/components/my-agent-channels";
import { Section, Switch, Toggle } from "@/components/settings-parts";
import { Button } from "@/components/ui/button";
import { ConfirmButton } from "@/components/ui/confirm";
import { Input } from "@/components/ui/input";
import {
  api,
  patch,
  post,
  remove,
  type ConnectorInfo,
  type McpConnection,
  type Skill,
  type UserSettings,
} from "@/lib/api";

const SOURCES: Record<string, string> = {
  mail: "email",
  calendar: "agenda",
  tasks: "tarefas",
  files: "ficheiros",
  contacts: "contactos",
  messages: "mensagens",
  notes: "notas",
};

const GROUPS: Record<string, string> = {
  trabalho: "Trabalho",
  agenda: "Agenda, contactos e tarefas",
  correio: "Correio",
  notas: "Notas e documentos",
  mensagens: "Mensagens",
  saude: "Saúde e atividade (só tu as vês; escolhes o que entra no resumo)",
  musica: "Música",
  mundo: "Mundo",
};

const when = (iso: string | null) =>
  iso ? new Date(iso).toLocaleString("pt-PT", { dateStyle: "short", timeStyle: "short" }) : "ainda não";

export function MyAgentPage() {
  // How the OAuth return went (?ligado= / ?erro=); the shell renders in the browser only.
  const [banner, setBanner] = useState<{ ok: boolean; text: string } | null>(() => {
    const q = new URLSearchParams(typeof window === "undefined" ? "" : window.location.search);
    const ok = q.get("ligado");
    const err = q.get("erro");
    if (ok) return { ok: true, text: "Ligado. O BAIO está a ler a conta: daqui a pouco já a conhece." };
    return err ? { ok: false, text: `Não ficou ligado: ${err}` } : null;
  });
  useEffect(() => {
    if (window.location.search) window.history.replaceState(null, "", window.location.pathname);
  }, []);

  return (
    <PageFrame title="O meu agente">
      <div className="space-y-10">
        {banner && (
          <p
            role="status"
            className={`rounded-lg border px-3 py-2 text-sm ${banner.ok ? "border-brand/40" : "border-destructive/40 text-destructive"}`}
          >
            {banner.text}
          </p>
        )}
        <Section title="As minhas contas">
          <Connectors onError={(text) => setBanner({ ok: false, text })} />
        </Section>
        <Section title="Canais">
          <Channels />
        </Section>
        <Section title="Servidores MCP">
          <McpServers />
        </Section>
        <Section title="Procedimentos">
          <Procedures />
        </Section>
      </div>
    </PageFrame>
  );
}

function Connectors({ onError }: { onError: (text: string) => void }) {
  const [items, setItems] = useState<ConnectorInfo[] | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  const load = useCallback(() => api<ConnectorInfo[]>("/connectors").then(setItems, () => setItems([])), []);
  useEffect(() => {
    void load();
  }, [load]);

  const connect = async (c: ConnectorInfo, fields: Record<string, string> = {}) => {
    try {
      const r = await post<{ url: string | null }>(`/connectors/${c.name}/connect`, { fields, back: "/meu-agente" });
      if (r.url) window.location.assign(r.url);
      else {
        setOpen(null);
        await load();
      }
    } catch (e) {
      onError(e instanceof Error ? e.message : String(e));
    }
  };

  if (!items) return null;
  const groups = [...new Set(items.map((c) => c.group))];
  return (
    <div className="space-y-2">
      <p className="mb-3 text-xs text-muted-foreground">
        O BAIO lê o que ligares para te responder e preparar o dia; ler é livre, mudar algo na conta (um rascunho, aceitar
        uma reunião, fechar uma tarefa) pede sempre o teu sim.
      </p>
      {groups.map((g) => (
        <div key={g} className="space-y-2 pt-2">
          <h3 className="text-xs font-medium tracking-wide text-muted-foreground uppercase">{GROUPS[g] ?? g}</h3>
          {items.filter((c) => c.group === g).map((c) => {
        const a = c.account;
        const items = a?.syncs.reduce((n, s) => n + s.items, 0) ?? 0;
        const last = a?.syncs.map((s) => s.last_sync).filter(Boolean).sort().at(-1) ?? null;
        const error = a?.last_error || a?.syncs.find((s) => s.last_error)?.last_error;
        return (
          <div key={c.name} className="rounded-lg border px-3 py-2 text-sm">
            <div className="flex items-start gap-3">
              <Plug className="mt-0.5 size-4 shrink-0 text-brand" />
              <div className="min-w-0 flex-1">
                <div className="font-medium">
                  {c.title}
                  {a && <span className="ml-2 text-xs font-normal text-muted-foreground">{a.label}</span>}
                </div>
                <div className="text-xs text-muted-foreground">
                  {a
                    ? `${a.syncs.map((s) => SOURCES[s.source] ?? s.source).join(", ")} · ${items} itens · lido ${when(last)}`
                    : c.hint || c.sources.map((s) => SOURCES[s] ?? s).join(", ")}
                </div>
                {error && <div className="text-xs text-destructive">{error}</div>}
                {!c.available && !a && (
                  <div className="text-xs text-muted-foreground">O administrador ainda não o ativou neste servidor.</div>
                )}
                {c.device && !a && (
                  <div className="text-xs text-muted-foreground">
                    Liga-o na app de desktop{c.mac ? ", num Mac" : ""}: é lido no teu PC e só o que for lido vem para cá.
                  </div>
                )}
              </div>
              {a ? (
                <div className="flex shrink-0 items-center gap-1">
                  {!c.device && (
                    <Button
                      variant="ghost"
                      size="sm"
                      title="Ler agora"
                      onClick={() => post(`/connectors/accounts/${a.id}/sync`, {}).then(load, () => {})}
                    >
                      <RefreshCw className="size-4" />
                    </Button>
                  )}
                  <Switch
                    label={c.title}
                    checked={a.enabled}
                    onChange={(on) => patch(`/connectors/accounts/${a.id}`, { enabled: on }).then(load, () => {})}
                  />
                  <ConfirmButton
                    variant="ghost"
                    size="sm"
                    onConfirm={() => remove(`/connectors/accounts/${a.id}`).then(load, () => {})}
                  >
                    Apagar tudo
                  </ConfirmButton>
                  {a.last_error && !c.device && (
                    <Button variant="outline" size="sm" onClick={() => connect(c)}>
                      Voltar a ligar
                    </Button>
                  )}
                </div>
              ) : c.device ? null : (
                <Button
                  variant="outline"
                  size="sm"
                  disabled={!c.available}
                  onClick={() => (c.auth === "oauth" || !c.fields.length ? connect(c) : setOpen(c.name))}
                >
                  Ligar
                </Button>
              )}
            </div>
            {open === c.name && <KeyForm connector={c} onSubmit={(f) => connect(c, f)} onCancel={() => setOpen(null)} />}
          </div>
        );
          })}
        </div>
      ))}
    </div>
  );
}

const SECRET = new Set(["key", "token", "password", "secret"]);
const FIELD: Record<string, string> = {
  key: "Chave",
  token: "Token",
  password: "Palavra-passe",
  secret: "Segredo",
  email: "Email",
  user: "Utilizador",
  host: "Servidor",
  url: "Endereço",
  folder: "Pasta",
  feeds: "Endereços RSS, um por linha",
};

function KeyForm({
  connector,
  onSubmit,
  onCancel,
}: {
  connector: ConnectorInfo;
  onSubmit: (fields: Record<string, string>) => void;
  onCancel: () => void;
}) {
  const [fields, setFields] = useState<Record<string, string>>({});
  return (
    <form
      className="mt-3 space-y-2"
      onSubmit={(e) => {
        e.preventDefault();
        onSubmit(fields);
      }}
    >
      {connector.fields.map((f) =>
        f === "feeds" ? (
          <textarea
            key={f}
            className="min-h-20 w-full rounded-md border bg-transparent px-3 py-2 text-sm"
            placeholder={FIELD[f]}
            aria-label={FIELD[f]}
            value={fields[f] ?? ""}
            onChange={(e) => setFields({ ...fields, [f]: e.target.value })}
          />
        ) : (
        <Input
          key={f}
          type={SECRET.has(f) ? "password" : "text"}
          placeholder={FIELD[f] ?? f}
          aria-label={FIELD[f] ?? f}
          value={fields[f] ?? ""}
          onChange={(e) => setFields({ ...fields, [f]: e.target.value })}
        />
        ),
      )}
      <div className="flex gap-2">
        <Button type="submit" size="sm">
          Ligar
        </Button>
        <Button type="button" variant="ghost" size="sm" onClick={onCancel}>
          Cancelar
        </Button>
      </div>
    </form>
  );
}


function McpServers() {
  const [items, setItems] = useState<McpConnection[] | null>(null);
  const [form, setForm] = useState({ name: "", url: "", key: "" });
  const [error, setError] = useState("");
  const load = useCallback(() => api<McpConnection[]>("/connections").then(setItems, () => setItems([])), []);
  useEffect(() => {
    void load();
  }, [load]);

  const add = async (e: React.FormEvent) => {
    e.preventDefault();
    setError("");
    try {
      await post("/connections", form);
      setForm({ name: "", url: "", key: "" });
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  };

  return (
    <div className="space-y-2">
      <p className="mb-3 text-xs text-muted-foreground">
        Apps tuas com um servidor MCP (Linear, Notion, GitHub…): o BAIO usa as ferramentas delas. Ler é livre, agir pede
        sempre o teu sim.
      </p>
      {items?.map((c) => (
        <div key={c.id} className="flex items-start gap-3 rounded-lg border px-3 py-2 text-sm">
          <Server className="mt-0.5 size-4 shrink-0 text-brand" />
          <div className="min-w-0 flex-1">
            <div className="font-medium">{c.name}</div>
            <div className="truncate text-xs text-muted-foreground">
              {c.url} · {c.tools.length} ferramentas{c.has_key ? " · com chave" : ""}
            </div>
            {c.last_error && <div className="text-xs text-destructive">{c.last_error}</div>}
          </div>
          <Switch
            label={c.name}
            checked={c.enabled}
            onChange={(on) => patch(`/connections/${c.id}`, { enabled: on }).then(load, () => {})}
          />
          <ConfirmButton variant="ghost" size="sm" onConfirm={() => remove(`/connections/${c.id}`).then(load, () => {})}>
            Apagar
          </ConfirmButton>
        </div>
      ))}
      <form onSubmit={add} className="grid gap-2 pt-2 sm:grid-cols-[8rem_1fr_10rem_auto]">
        <Input
          placeholder="Nome"
          aria-label="Nome"
          value={form.name}
          maxLength={40}
          onChange={(e) => setForm({ ...form, name: e.target.value })}
        />
        <Input
          placeholder="https://…/mcp"
          aria-label="Endereço"
          value={form.url}
          onChange={(e) => setForm({ ...form, url: e.target.value })}
        />
        <Input
          type="password"
          placeholder="Chave (opcional)"
          aria-label="Chave"
          value={form.key}
          onChange={(e) => setForm({ ...form, key: e.target.value })}
        />
        <Button type="submit" size="sm" disabled={!form.name.trim() || !form.url.trim()}>
          Adicionar
        </Button>
      </form>
      {error && <p className="text-xs text-destructive">{error}</p>}
    </div>
  );
}

function Procedures() {
  const [skills, setSkills] = useState<Skill[] | null>(null);
  const [off, setOff] = useState<string[]>([]);
  useEffect(() => {
    void Promise.all([
      api<Skill[]>("/skills?status=active").catch(() => []),
      api<Skill[]>("/skills/org").catch(() => []),
      api<UserSettings>("/me/settings").catch(() => null),
    ]).then(([mine, org, s]) => {
      const slugs = new Set(mine.map((k) => k.slug));
      setSkills([...mine, ...org.filter((k) => k.signed && !slugs.has(k.slug))]);
      setOff(s?.skills_off ?? []);
    });
  }, []);

  const toggle = (slug: string, on: boolean) => {
    const next = on ? off.filter((s) => s !== slug) : [...off, slug];
    setOff(next);
    void patch("/me/settings", { skills_off: next }).catch(() => setOff(off));
  };

  if (!skills) return null;
  if (!skills.length) return <p className="text-xs text-muted-foreground">Ainda nenhum.</p>;
  return (
    <div className="space-y-4">
      <p className="text-xs text-muted-foreground">
        <Sparkles className="mr-1 inline size-3.5" />
        Os que o BAIO segue quando um pedido se encaixa. Desligado fica guardado, mas não é usado. Ver e editar em{" "}
        <a href="/procedimentos" className="underline">
          Procedimentos
        </a>
        .
      </p>
      {skills.map((k) => (
        <Toggle
          key={k.id}
          label={`${k.name}${k.origin === "catalog" ? " · pronto" : k.scope === "org" ? " · da organização" : ""}`}
          detail={k.description}
          checked={!off.includes(k.slug)}
          onChange={(on) => toggle(k.slug, on)}
        />
      ))}
    </div>
  );
}

