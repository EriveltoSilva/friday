"use client";

/**
 * Administration (administrators only; the backend checks it too):
 * the users (role, department, active, how often each may run each tool), the persona with the organisation's
 * rules, versioned: every save is a new version, and any version can be made active; the procedures; and what
 * the models cost (Uso); how well the agent does, every run, and the audit chain checked (Qualidade).
 */

import { useEffect, useState } from "react";

import { AdminLimits } from "@/components/admin-limits";
import { AdminQuality } from "@/components/admin-quality";
import { AdminSkills } from "@/components/admin-skills";
import { AdminUsage } from "@/components/admin-usage";
import { useApp } from "@/components/app-shell";
import { field, PageFrame } from "@/components/page-frame";
import { Button } from "@/components/ui/button";
import { api, patch, type Persona, post, type UserSummary } from "@/lib/api";
import { cn } from "@/lib/utils";

export function AdminPage() {
  const { session } = useApp();
  const [tab, setTab] = useState<"users" | "persona" | "skills" | "usage" | "quality">("users");

  if (session.role !== "admin")
    return (
      <PageFrame title="Administração">
        <p className="text-sm text-muted-foreground">Esta página é só para administradores.</p>
      </PageFrame>
    );

  return (
    <PageFrame title="Administração">
      <div className="mb-6 flex gap-1 rounded-lg bg-secondary p-1 text-sm">
        {(
          [
            ["users", "Utilizadores"],
            ["persona", "Persona e regras"],
            ["skills", "Procedimentos"],
            ["usage", "Uso"],
            ["quality", "Qualidade"],
          ] as const
        ).map(([k, label]) => (
          <button
            key={k}
            onClick={() => setTab(k)}
            className={cn(
              "flex-1 rounded-md px-3 py-1.5 transition-colors",
              tab === k ? "bg-background text-foreground shadow-sm" : "text-muted-foreground hover:text-foreground",
            )}
          >
            {label}
          </button>
        ))}
      </div>
      {tab === "users" ? (
        <Users me={session.userId} />
      ) : tab === "persona" ? (
        <PersonaEditor />
      ) : tab === "skills" ? (
        <AdminSkills />
      ) : tab === "usage" ? (
        <AdminUsage />
      ) : (
        <AdminQuality />
      )}
    </PageFrame>
  );
}

function Users({ me }: { me: string }) {
  const [users, setUsers] = useState<UserSummary[] | null>(null);
  const [error, setError] = useState("");
  const [limitsOf, setLimitsOf] = useState<UserSummary | null>(null);

  useEffect(() => {
    api<UserSummary[]>("/admin/users").then(setUsers, (e) => setError(String(e.message ?? e)));
  }, []);

  async function change(user: UserSummary, body: Partial<Pick<UserSummary, "role" | "is_active" | "department">>) {
    setError("");
    try {
      const saved = await patch<UserSummary>(`/admin/users/${user.id}`, body);
      setUsers((list) => list?.map((u) => (u.id === saved.id ? saved : u)) ?? null);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }

  return (
    <>
      {error && <p className="mb-3 text-sm text-destructive">{error}</p>}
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
              <tr key={u.id} className={cn(!u.is_active && "opacity-60")}>
                <td className="px-4 py-2.5">
                  <div className="font-medium">{u.full_name}</div>
                  <div className="text-xs text-muted-foreground">
                    {u.username} · {u.email}
                  </div>
                </td>
                <td className="px-4 py-2.5">
                  <select
                    className="rounded-md border border-input bg-transparent px-2 py-1 text-sm"
                    value={u.role}
                    disabled={u.id === me}
                    onChange={(e) => void change(u, { role: e.target.value as UserSummary["role"] })}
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
                    placeholder="ex.: DSI"
                    aria-label={`Departamento de ${u.full_name}`}
                    onBlur={(e) => e.target.value.trim() !== u.department && void change(u, { department: e.target.value })}
                  />
                </td>
                <td className="px-4 py-2.5">
                  <input
                    type="checkbox"
                    className="size-4 accent-[var(--brand)]"
                    checked={u.is_active}
                    disabled={u.id === me}
                    onChange={(e) => void change(u, { is_active: e.target.checked })}
                  />
                </td>
                <td className="px-4 py-2.5">
                  <button
                    onClick={() => setLimitsOf(limitsOf?.id === u.id ? null : u)}
                    className={cn(
                      "text-sm underline-offset-2 hover:underline",
                      limitsOf?.id === u.id ? "text-brand" : "text-muted-foreground",
                    )}
                  >
                    Ferramentas
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {limitsOf && <AdminLimits key={limitsOf.id} user={limitsOf} onClose={() => setLimitsOf(null)} />}
    </>
  );
}

function PersonaEditor() {
  const [versions, setVersions] = useState<Persona[] | null>(null);
  const [content, setContent] = useState("");
  const [rules, setRules] = useState("");
  const [error, setError] = useState("");
  const [saved, setSaved] = useState(false);

  async function load() {
    const list = await api<Persona[]>("/admin/persona");
    setVersions(list);
    const active = list.find((v) => v.active);
    if (active) {
      setContent(active.content);
      setRules(active.rules);
    }
  }

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- loading data from the API
    load().catch((e) => setError(String(e.message ?? e)));
  }, []);

  const active = versions?.find((v) => v.active);
  const changed = active && (content !== active.content || rules !== active.rules);

  async function attempt(action: () => Promise<unknown>) {
    setError("");
    try {
      await action();
      await load();
      return true;
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      return false;
    }
  }

  async function save() {
    if (await attempt(() => api("/admin/persona", { method: "PUT", body: JSON.stringify({ content, rules }) }))) {
      setSaved(true);
      window.setTimeout(() => setSaved(false), 1500);
    }
  }

  return (
    <div className="space-y-6">
      <section className="space-y-3">
        <label className="block space-y-1">
          <span className="text-xs text-muted-foreground">Persona: quem é o BAIO e como fala</span>
          <textarea
            className={`${field} min-h-48 resize-y font-mono text-xs leading-relaxed`}
            value={content}
            maxLength={20000}
            onChange={(e) => setContent(e.target.value)}
          />
        </label>
        <label className="block space-y-1">
          <span className="text-xs text-muted-foreground">
            Regras da organização (cumpridas sempre, por escrito e por voz)
          </span>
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
          {saved && <p className="text-sm text-muted-foreground">Nova versão ativa.</p>}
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
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={() =>
                    void attempt(() =>
                      post(v.id ? `/admin/persona/${v.id}/activate` : "/admin/persona/built-in/activate", {}),
                    )
                  }
                >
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
