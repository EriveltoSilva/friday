/**
 * My procedures (#/procedimentos): what the BAIO knows how to do for me, step by step. The
 * active ones it follows when a request fits; the archived ones it no longer uses; and the
 * organisation's, written by the owners of the BAIO site (who edit them here; the others only
 * read). Every one is checked before it is saved (skills/screening.ts).
 */

import { Building2, GraduationCap, Plus } from "lucide-react";
import { useCallback, useEffect, useState } from "react";

import { messageOf } from "../../core/errors";
import type { Skill, SkillScope } from "../../skills/repository";
import { ago } from "../lib/time";
import { cn } from "../lib/utils";
import { useApp } from "./app-shell";
import { field, PageFrame } from "./page-frame";
import { Button } from "./ui/button";
import { ConfirmButton } from "./ui/confirm";
import { Modal } from "./ui/modal";

type Tab = "active" | "archived" | "org";
const TABS: [Tab, string][] = [
  ["active", "Ativos"],
  ["archived", "Arquivados"],
  ["org", "Da organização"],
];

export function SkillsPage() {
  const { api } = useApp();
  const [tab, setTab] = useState<Tab>("active");
  const [skills, setSkills] = useState<Skill[] | null>(null);
  const [open, setOpen] = useState<Skill | "new" | null>(null);
  const [error, setError] = useState("");
  const scope: SkillScope = tab === "org" ? "org" : "personal";
  const canEdit = scope === "personal" || api.user.isAdmin;

  const load = useCallback(async () => {
    setError("");
    try {
      const list = await api.listSkills(scope);
      setSkills(scope === "org" ? list : list.filter((s) => s.status === tab));
    } catch (e) {
      setSkills([]);
      setError(messageOf(e));
    }
  }, [api, scope, tab]);

  useEffect(() => {
    void load();
  }, [load]);

  return (
    <PageFrame
      title="Os meus procedimentos"
      actions={
        canEdit && (
          <Button size="sm" variant="ghost" onClick={() => setOpen("new")}>
            <Plus className="size-4" />
            {scope === "org" ? "Novo da organização" : "Novo"}
          </Button>
        )
      }
    >
      <p className="mb-6 text-sm text-muted-foreground">
        Como se fazem as coisas que pedes muitas vezes. O BAIO segue estes passos quando um pedido corresponde. Também
        lhe podes dizer «lembra-te de como se faz isto» numa conversa.
      </p>
      <div className="mb-6 flex gap-1 rounded-lg bg-secondary p-1 text-sm">
        {TABS.map(([k, label]) => (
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
      {error && <p className="mb-4 text-sm text-destructive">{error}</p>}

      <ul className="divide-y divide-border">
        {skills?.length === 0 && <p className="py-3 text-sm text-muted-foreground">Ainda nenhum.</p>}
        {skills?.map((s) => (
          <li key={s.id}>
            <button onClick={() => setOpen(s)} className="-mx-2 flex w-full items-start gap-3 rounded-md px-2 py-3 text-left hover:bg-accent/40">
              {s.scope === "org" ? (
                <Building2 className="mt-0.5 size-4 shrink-0 text-muted-foreground" />
              ) : (
                <GraduationCap className="mt-0.5 size-4 shrink-0 text-muted-foreground" />
              )}
              <span className="min-w-0 flex-1">
                <span className="block text-sm">{s.name}</span>
                <span className="block truncate text-xs text-muted-foreground">{s.description}</span>
              </span>
              <span className="shrink-0 text-right text-xs text-muted-foreground">
                {s.scope === "personal" && (
                  <>
                    {s.uses} {s.uses === 1 ? "uso" : "usos"}
                    {s.last_used_at && ` · ${ago(s.last_used_at)}`}
                    <br />
                  </>
                )}
                {s.scope === "org" && s.status === "archived" && "arquivado · "}
                {ago(s.updated_at)}
              </span>
            </button>
          </li>
        ))}
      </ul>

      {open === "new" && <SkillEditor scope={scope} onClose={() => setOpen(null)} onSaved={() => void load()} />}
      {open && open !== "new" && <SkillModal skill={open} canEdit={canEdit} onClose={() => setOpen(null)} onChanged={() => void load()} />}
    </PageFrame>
  );
}

function SkillModal({ skill, canEdit, onClose, onChanged }: { skill: Skill; canEdit: boolean; onClose: () => void; onChanged: () => void }) {
  const { api } = useApp();
  const [editing, setEditing] = useState(false);
  const [error, setError] = useState("");

  async function attempt(action: () => Promise<void>) {
    setError("");
    try {
      await action();
      onChanged();
      onClose();
    } catch (e) {
      setError(messageOf(e));
    }
  }

  if (editing) {
    return (
      <SkillEditor
        scope={skill.scope}
        skill={skill}
        onClose={() => setEditing(false)}
        onSaved={() => {
          onChanged();
          onClose();
        }}
      />
    );
  }
  return (
    <Modal title={skill.name} onClose={onClose}>
      <div className="space-y-4 text-sm">
        <p className="text-muted-foreground">{skill.description}</p>
        <pre className="rounded-lg bg-secondary p-3 text-xs whitespace-pre-wrap">{skill.body}</pre>
        <p className="text-xs text-muted-foreground">Nome para o BAIO: {skill.slug}</p>
        {error && <p className="text-destructive">{error}</p>}
        {canEdit && (
          <div className="flex flex-wrap justify-end gap-2">
            <ConfirmButton
              variant="ghost"
              size="sm"
              className="text-destructive"
              confirmLabel="Apagar de vez?"
              onConfirm={() => void attempt(() => api.deleteSkill(skill.scope, skill.id))}
            >
              Apagar
            </ConfirmButton>
            <Button
              variant="ghost"
              size="sm"
              onClick={() => void attempt(() => api.setSkillStatus(skill.scope, skill.id, skill.status === "active" ? "archived" : "active"))}
            >
              {skill.status === "active" ? "Arquivar" : "Reativar"}
            </Button>
            <Button size="sm" onClick={() => setEditing(true)}>
              Editar
            </Button>
          </div>
        )}
      </div>
    </Modal>
  );
}

function SkillEditor({ scope, skill, onClose, onSaved }: { scope: SkillScope; skill?: Skill; onClose: () => void; onSaved: () => void }) {
  const { api } = useApp();
  const [name, setName] = useState(skill?.name ?? "");
  const [description, setDescription] = useState(skill?.description ?? "Quando ");
  const [body, setBody] = useState(skill?.body ?? "1. ");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function save() {
    setBusy(true);
    setError("");
    try {
      await api.saveSkill(scope, { name, description, body }, skill?.id);
      onSaved();
      onClose();
    } catch (e) {
      setError(messageOf(e));
      setBusy(false);
    }
  }

  const title = skill ? "Editar procedimento" : scope === "org" ? "Novo procedimento da organização" : "Novo procedimento";
  return (
    <Modal title={title} onClose={onClose}>
      <div className="space-y-3 text-sm">
        <label className="block space-y-1.5">
          <span className="text-muted-foreground">Nome</span>
          <input className={field} value={name} maxLength={60} onChange={(e) => setName(e.target.value)} />
        </label>
        <label className="block space-y-1.5">
          <span className="text-muted-foreground">Quando se usa</span>
          <input className={field} value={description} maxLength={200} onChange={(e) => setDescription(e.target.value)} />
        </label>
        <label className="block space-y-1.5">
          <span className="text-muted-foreground">Passos</span>
          <textarea className={`${field} min-h-56 resize-y font-mono text-xs`} value={body} maxLength={6000} onChange={(e) => setBody(e.target.value)} />
        </label>
        <p className="text-xs text-muted-foreground">
          Nunca escrevas palavras-passe, códigos ou números de conta: o BAIO recusa guardar. Uma ferramenta nomeada entre
          acentos graves (`my_inbox`) tem de existir.
        </p>
        {error && <p className="text-destructive">{error}</p>}
        <div className="flex justify-end gap-2">
          <Button variant="ghost" onClick={onClose}>
            Cancelar
          </Button>
          <Button disabled={busy || name.trim().length < 3 || description.trim().length < 8 || body.trim().length < 20} onClick={() => void save()}>
            Guardar
          </Button>
        </div>
      </div>
    </Modal>
  );
}
