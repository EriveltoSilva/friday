/**
 * "O meu agente" in Definições, the same as the web page (/meu-agente) in short: my accounts
 * (on/off, "Ler agora"; "Ligar" opens the provider's sign-in in the browser and comes back
 * to the web page), my MCP servers (on/off) and the procedures (on/off: skills_off). Adding an
 * MCP server or deleting an account is done on the web.
 */

import { useCallback, useEffect, useState } from "react";
import { API_BASE } from "@/lib/stage/api";
import type { UserSettings } from "@/lib/stage/talk";

interface Account {
  id: string;
  label: string;
  enabled: boolean;
  last_error: string | null;
}
interface Connector {
  name: string;
  title: string;
  auth: string;
  device: boolean;
  mac: boolean;
  available: boolean;
  account: Account | null;
}
interface Mcp {
  id: string;
  name: string;
  enabled: boolean;
}
interface Channels {
  channels: { name: string; title: string; available: boolean }[];
  identities: { id: string; channel: string; label: string; enabled: boolean; notify: boolean }[];
}
interface Skill {
  id: string;
  slug: string;
  name: string;
  scope: string;
  signed: boolean;
}

export async function call<T>(path: string, method = "GET", body?: unknown): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    method,
    cache: "no-store",
    headers: body === undefined ? undefined : { "Content-Type": "application/json" },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!res.ok) throw new Error(((await res.json().catch(() => ({}))) as { detail?: string }).detail ?? `HTTP ${res.status}`);
  return (res.status === 204 ? null : await res.json()) as T;
}

export function AgentSection({ off, save }: { off: string[]; save: (p: Partial<UserSettings>) => Promise<void> }) {
  const [connectors, setConnectors] = useState<Connector[]>([]);
  const [mcp, setMcp] = useState<Mcp[]>([]);
  const [skills, setSkills] = useState<Skill[]>([]);
  const [channels, setChannels] = useState<Channels | null>(null);
  const [code, setCode] = useState("");
  const [error, setError] = useState("");
  const [here, setHere] = useState<{ platform: string; host: string } | null>(null);
  const local = window.jarvis?.connectors;

  const load = useCallback(async () => {
    const [c, m, mine, org, ch] = await Promise.all([
      call<Connector[]>("/connectors").catch(() => []),
      call<Mcp[]>("/connections").catch(() => []),
      call<Skill[]>("/skills?status=active").catch(() => []),
      call<Skill[]>("/skills/org").catch(() => []),
      call<Channels | null>("/channels").catch(() => null),
    ]);
    setChannels(ch);
    const slugs = new Set(mine.map((k) => k.slug));
    setConnectors(c);
    setMcp(m);
    setSkills([...mine, ...org.filter((k) => k.signed && !slugs.has(k.slug))]);
  }, []);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- loaded once when Definições opens
    void load();
    void local?.info().then(setHere);
  }, [load, local]);

  // read on this PC: shown when this PC can (a Mac for the Apple ones)
  const offered = (c: Connector) => !c.device || (local && (!c.mac || here?.platform === "darwin"));

  const act = (p: Promise<unknown>) =>
    p.then(load, (e: unknown) => setError(e instanceof Error ? e.message : String(e)));

  async function connect(c: Connector) {
    setError("");
    if (c.device && local) {
      const r = await local.connect(c.name);
      if (!r.ok && r.error) setError(r.error);
      const failed = Object.entries(r.done ?? {}).find(([, v]) => typeof v === "string");
      if (failed) setError(`${failed[0]}: ${failed[1]}`);
      return void load();
    }
    if (c.auth !== "oauth") return setError("Este liga-se na web, em O meu agente (pede uma chave).");
    try {
      const r = await call<{ url: string | null }>(`/connectors/${c.name}/connect`, "POST", { fields: {}, back: "/meu-agente" });
      if (r.url) window.open(r.url); // the browser (electron/main.mjs: links leave the stage)
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }

  return (
    <section>
      <h3>O meu agente</h3>
      <p className="muted">O que o BAIO pode ler por ti. Ler é livre; mudar algo numa conta pede sempre o teu sim.</p>
      {connectors.filter(offered).map((c) =>
        c.account ? (
          <div className="row" key={c.name}>
            <label className="choice">
              <input
                type="checkbox"
                checked={c.account.enabled}
                onChange={(e) => void act(call(`/connectors/accounts/${c.account!.id}`, "PATCH", { enabled: e.target.checked }))}
              />
              <span>
                {c.title} <small>{c.account.last_error || c.account.label}</small>
              </span>
            </label>
            <button
              type="button"
              onClick={() =>
                void act(c.device && local ? local.run() : call(`/connectors/accounts/${c.account!.id}/sync`, "POST", {}))
              }
            >
              Ler agora
            </button>
            {c.account.last_error && (
              <button type="button" onClick={() => void connect(c)}>
                Voltar a ligar
              </button>
            )}
          </div>
        ) : (
          <div className="row" key={c.name}>
            <span>{c.title}</span>
            <button type="button" disabled={!c.available && !c.device} onClick={() => void connect(c)}>
              Ligar
            </button>
          </div>
        ),
      )}
      {mcp.map((m) => (
        <label className="choice" key={m.id}>
          <input type="checkbox" checked={m.enabled} onChange={(e) => void act(call(`/connections/${m.id}`, "PATCH", { enabled: e.target.checked }))} />
          <span>
            {m.name} <small>servidor MCP</small>
          </span>
        </label>
      ))}
      {channels?.identities.map((i) => (
        <label className="choice" key={i.id}>
          <input
            type="checkbox"
            checked={i.enabled}
            onChange={(e) => void act(call(`/channels/identities/${i.id}`, "PATCH", { enabled: e.target.checked }))}
          />
          <span>
            {channels.channels.find((c) => c.name === i.channel)?.title ?? i.channel} <small>{i.label} · canal</small>
          </span>
        </label>
      ))}
      <div className="row">
        {channels?.channels
          .filter((c) => c.available && c.name !== "webhook")
          .map((c) => (
            <button
              type="button"
              key={c.name}
              onClick={() =>
                void call<{ code: string; how: string }>(`/channels/${c.name}/pair`, "POST", {}).then(
                  (r) => setCode(`${c.title}: ${r.code} (10 minutos). ${r.how}`),
                  (e: unknown) => setError(String(e)),
                )
              }
            >
              Ligar {c.title}
            </button>
          ))}
      </div>
      {code && <p className="muted">{code}</p>}
      {skills.length > 0 && <p className="muted">Procedimentos (desligado: guardado, mas não usado)</p>}
      {skills.map((k) => (
        <label className="choice" key={k.id}>
          <input
            type="checkbox"
            checked={!off.includes(k.slug)}
            onChange={(e) => void save({ skills_off: e.target.checked ? off.filter((s) => s !== k.slug) : [...off, k.slug] })}
          />
          <span>{k.name}</span>
        </label>
      ))}
      <p className="muted">Adicionar servidores MCP, criar um webhook ou apagar uma conta: na web, em O meu agente.</p>
      {error && <p className="settings-error">{error}</p>}
    </section>
  );
}
