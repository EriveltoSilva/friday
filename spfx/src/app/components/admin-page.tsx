/**
 * Administração (#/admin), for the owners of the BAIO site (the services check it too):
 *
 *   Utilizadores      who used the site: administrator or not (an owner of the site), department,
 *                     active, and how often each may run each tool (admin-limits.tsx)
 *   Persona e regras  versioned: every save is a new version, any version can be made active
 *   Uso               what the models cost (admin-usage.tsx)
 *   Qualidade         how the agent does, every run, and the audit (admin-quality.tsx)
 *
 * The organisation's procedures are edited on Procedimentos → Da organização.
 */

import { useEffect, useState } from "react";

import type { Persona } from "../../admin/persona";
import type { UserChanges, UserSummary } from "../../admin/users";
import { messageOf } from "../../core/errors";
import { cn } from "../lib/utils";
import { AdminLimits } from "./admin-limits";
import { AdminQuality } from "./admin-quality";
import { AdminUsage } from "./admin-usage";
import { useApp } from "./app-shell";
import { field, PageFrame } from "./page-frame";
import { Button } from "./ui/button";

const TABS = [
  ["users", "Utilizadores"],
  ["persona", "Persona e regras"],
  ["usage", "Uso"],
  ["quality", "Qualidade"],
] as const;

type Tab = (typeof TABS)[number][0];

export function AdminPage() {
  const { api } = useApp();
  const [tab, setTab] = useState<Tab>("users");

  if (!api.user.isAdmin)
    return (
      <PageFrame title="Administração">
        <p className="text-sm text-muted-foreground">Esta página é só para os administradores do BAIO (os donos do site).</p>
      </PageFrame>
    );

  return (
    <PageFrame title="Administração">
      <div className="mb-6 flex gap-1 overflow-x-auto rounded-lg bg-secondary p-1 text-sm">
        {TABS.map(([k, label]) => (
          <button
            key={k}
            onClick={() => setTab(k)}
            className={cn(
              "flex-1 rounded-md px-3 py-1.5 whitespace-nowrap transition-colors",
              tab === k ? "bg-background text-foreground shadow-sm" : "text-muted-foreground hover:text-foreground",
            )}
          >
            {label}
          </button>
        ))}
      </div>
      {tab === "users" ? <Users /> : tab === "persona" ? <PersonaEditor /> : tab === "usage" ? <AdminUsage /> : <AdminQuality />}
    </PageFrame>
  );
}

function Users() {
  const { api } = useApp();
  const [users, setUsers] = useState<UserSummary[] | null>(null);
  const [error, setError] = useState("");
  const [limitsOf, setLimitsOf] = useState<UserSummary | null>(null);
  const me = api.user.spId;

  useEffect(() => {
    api.listUsers().then(setUsers, (e) => setError(messageOf(e)));
  }, [api]);

  /** True when it was saved (the error is shown above the table otherwise). */
  async function save(action: () => Promise<UserSummary>): Promise<boolean> {
    setError("");
    try {
      const saved = await action();
      setUsers((list) => list?.map((u) => (u.id === saved.id ? saved : u)) ?? null);
      return true;
    } catch (e) {
      setError(messageOf(e));
      return false;
    }
  }
  const change = (u: UserSummary, body: UserChanges): Promise<boolean> => save(() => api.patchUser(u.id, body));

  return (
    <>
      {error && <p className="mb-3 text-sm text-destructive">{error}</p>}
      <p className="mb-3 text-xs text-muted-foreground">
        Quem já abriu o site do BAIO. Administrador é dono do site. Desativar e limitar são regras que a página cumpre: quem souber
        pode chamar o modelo à parte, porque a chave está no browser.
      </p>
      <div className="overflow-x-auto rounded-xl border border-border">
        <table className="w-full text-sm">
          <thead className="bg-secondary/50 text-left text-xs text-muted-foreground">
            <tr>
              <th className="px-4 py-2 font-normal">Utilizador</th>
              <th className="px-4 py-2 font-normal">Papel</th>
              <th className="px-4 py-2 font-normal">Departamento</th>
              <th className="px-4 py-2 font-normal">Ativo</th>
              <th className="px-4 py-2 font-normal">Limites</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-border">
            {users?.map((u) => (
              <tr key={u.id} className={cn(!u.active && "opacity-60")}>
                <td className="px-4 py-2.5">
                  <div className="font-medium">{u.name}</div>
                  <div className="text-xs text-muted-foreground">{u.email}</div>
                </td>
                <td className="px-4 py-2.5">
                  <select
                    className="rounded-md border border-input bg-transparent px-2 py-1 text-sm"
                    value={u.admin ? "admin" : "user"}
                    disabled={u.id === me}
                    aria-label={`Papel de ${u.name}`}
                    onChange={(e) => void save(() => api.setAdmin(u.id, e.target.value === "admin"))}
                  >
                    <option value="user">Utilizador</option>
                    <option value="admin">Administrador</option>
                  </select>
                </td>
                <td className="px-4 py-2.5">
                  <input
                    className="w-36 rounded-md border border-input bg-transparent px-2 py-1 text-sm"
                    defaultValue={u.department}
                    maxLength={128}
                    placeholder="o do Entra"
                    aria-label={`Departamento de ${u.name}`}
                    onBlur={(e) => e.target.value.trim() !== u.department && void change(u, { department: e.target.value })}
                  />
                </td>
                <td className="px-4 py-2.5">
                  <input
                    type="checkbox"
                    className="size-4 accent-[var(--brand)]"
                    checked={u.active}
                    disabled={u.id === me}
                    aria-label={`${u.name} ativo`}
                    onChange={(e) => void change(u, { active: e.target.checked })}
                  />
                </td>
                <td className="px-4 py-2.5">
                  <button
                    onClick={() => setLimitsOf(limitsOf?.id === u.id ? null : u)}
                    className={cn("text-sm underline-offset-2 hover:underline", limitsOf?.id === u.id ? "text-brand" : "text-muted-foreground")}
                  >
                    Ferramentas
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {limitsOf && (
        <AdminLimits
          key={limitsOf.id}
          user={limitsOf}
          onSave={(limits) => change(limitsOf, { limits })}
          onClose={() => setLimitsOf(null)}
        />
      )}
    </>
  );
}

function PersonaEditor() {
  const { api } = useApp();
  const [versions, setVersions] = useState<Persona[] | null>(null);
  const [content, setContent] = useState("");
  const [rules, setRules] = useState("");
  const [error, setError] = useState("");
  const [saved, setSaved] = useState(false);

  async function load() {
    const list = await api.listPersonas();
    setVersions(list);
    const active = list.find((v) => v.active);
    if (active) {
      setContent(active.content);
      setRules(active.rules);
    }
  }

  useEffect(() => {
    load().catch((e) => setError(messageOf(e)));
  }, [api]);

  const active = versions?.find((v) => v.active);
  const changed = active && (content !== active.content || rules !== active.rules);

  async function attempt(action: () => Promise<unknown>): Promise<boolean> {
    setError("");
    try {
      await action();
      await load();
      return true;
    } catch (e) {
      setError(messageOf(e));
      return false;
    }
  }

  async function save() {
    if (await attempt(() => api.savePersona(content, rules))) {
      setSaved(true);
      window.setTimeout(() => setSaved(false), 1500);
    }
  }

  return (
    <div className="space-y-6">
      <section className="space-y-3">
        <label className="block space-y-1">
          <span className="text-xs text-muted-foreground">Persona: quem é o BAIO e como fala</span>
          <textarea className={`${field} min-h-48 resize-y font-mono text-xs leading-relaxed`} value={content} maxLength={20000} onChange={(e) => setContent(e.target.value)} />
        </label>
        <label className="block space-y-1">
          <span className="text-xs text-muted-foreground">Regras da organização (cumpridas sempre, por escrito e por voz)</span>
          <textarea
            className={`${field} min-h-32 resize-y font-mono text-xs leading-relaxed`}
            value={rules}
            maxLength={20000}
            placeholder="Ex.: nunca dês conselhos de investimento; não divulgues dados de clientes..."
            onChange={(e) => setRules(e.target.value)}
          />
        </label>
        <div className="flex items-center justify-end gap-3">
          {error && <p className="text-sm text-destructive">{error}</p>}
          {saved && <p className="text-sm text-muted-foreground">Nova versão ativa. As páginas abertas recebem-na dentro de um minuto.</p>}
          <Button size="sm" disabled={!changed || content.trim().length < 20} onClick={() => void save()}>
            Guardar como nova versão
          </Button>
        </div>
      </section>

      <section>
        <h2 className="mb-2 text-sm font-medium">Versões</h2>
        <ul className="divide-y divide-border rounded-xl border border-border">
          {versions?.map((v) => (
            <li key={v.id ?? "built-in"} className="flex items-center gap-3 px-4 py-2.5 text-sm">
              <span className="w-24 shrink-0 font-medium">{v.version === 0 ? "Original" : `Versão ${v.version}`}</span>
              <span className="flex-1 truncate text-muted-foreground">
                {v.created_at ? new Date(v.created_at).toLocaleString("pt-PT") : "a que vem com o BAIO"}
              </span>
              {v.active ? (
                <span className="rounded-full bg-brand/15 px-2 py-0.5 text-xs text-brand">ativa</span>
              ) : (
                <Button variant="ghost" size="sm" onClick={() => void attempt(() => api.activatePersona(v.id))}>
                  Ativar
                </Button>
              )}
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}
