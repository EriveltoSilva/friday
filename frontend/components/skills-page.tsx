"use client";

/**
 * My procedures: what the BAIO knows how to do for me, step by step. The active
 * ones it follows when a request fits; the pending ones it learned and waits for
 * my yes; the archived ones it no longer uses; and the organisation's (approved
 * and signed by an administrator). A procedure keeps its versions; I can edit it
 * (a new version), archive, delete or propose it to the organisation.
 */

import { Building2, GraduationCap, Plus } from "lucide-react";
import { useCallback, useEffect, useState } from "react";

import { field, PageFrame } from "@/components/page-frame";
import { SkillProposalCard } from "@/components/skill-proposal";
import { Button } from "@/components/ui/button";
import { Modal } from "@/components/ui/modal";
import { ConfirmButton } from "@/components/ui/confirm";
import { api, ApiError, patch, post, remove, type Skill, type SkillDetail, type SkillProposal } from "@/lib/api";
import { ago } from "@/lib/time";
import { cn } from "@/lib/utils";

type Tab = "active" | "pending" | "archived" | "org";
const TABS: [Tab, string][] = [
  ["active", "Ativos"],
  ["pending", "Pendentes"],
  ["archived", "Arquivados"],
  ["org", "Da organização"],
];
const ORIGIN: Record<Skill["origin"], string> = {
  learned: "aprendido",
  manual: "escrito",
  promoted: "da organização",
  installed: "instalado",
  catalog: "pronto",
};

export function SkillsPage() {
  const [tab, setTab] = useState<Tab>("active");
  const [skills, setSkills] = useState<Skill[] | null>(null);
  const [proposals, setProposals] = useState<SkillProposal[]>([]);
  const [open, setOpen] = useState<string | "new" | null>(null);

  const load = useCallback(async () => {
    const [list, pending] = await Promise.all([
      tab === "org" ? api<Skill[]>("/skills/org") : tab === "pending" ? Promise.resolve([]) : api<Skill[]>(`/skills?status=${tab}`),
      api<SkillProposal[]>("/skills/proposals"),
    ]);
    setSkills(list);
    setProposals(pending);
  }, [tab]);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- loading data from the API
    void load();
  }, [load]);

  return (
    <PageFrame
      title="Os meus procedimentos"
      actions={
        <Button size="sm" variant="ghost" onClick={() => setOpen("new")}>
          <Plus className="size-4" />
          Novo
        </Button>
      }
    >
      <p className="mb-6 text-sm text-muted-foreground">
        Como se fazem as coisas que pedes muitas vezes. O BAIO segue estes passos quando um pedido corresponde; aprende
        novos sozinho, mas só os guarda se validares.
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
            {k === "pending" && proposals.length > 0 && ` (${proposals.length})`}
          </button>
        ))}
      </div>

      {tab === "pending" ? (
        proposals.length === 0 ? (
          <p className="text-sm text-muted-foreground">Nada à espera da tua validação.</p>
        ) : (
          proposals.map((p) => <SkillProposalCard key={p.id} proposal={p} onDone={() => void load()} />)
        )
      ) : (
        <ul className="divide-y divide-border">
          {skills?.length === 0 && <p className="py-3 text-sm text-muted-foreground">Ainda nenhum.</p>}
          {skills?.map((s) => (
            <li key={s.id}>
              <button
                onClick={() => setOpen(s.id)}
                className="-mx-2 flex w-full items-start gap-3 rounded-md px-2 py-3 text-left hover:bg-accent/40"
              >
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
                  {ORIGIN[s.origin]} · v{s.current_version}
                  <br />
                  {s.uses} {s.uses === 1 ? "uso" : "usos"}
                  {s.last_used_at && ` · ${ago(s.last_used_at)}`}
                  {s.proposed && <span className="block">proposto à organização</span>}
                  {s.scope === "org" && !s.signed && <span className="block text-destructive">sem assinatura</span>}
                </span>
              </button>
            </li>
          ))}
        </ul>
      )}

      {open === "new" && <SkillEditor onClose={() => setOpen(null)} onSaved={() => void load()} />}
      {open && open !== "new" && (
        <SkillModal id={open} onClose={() => setOpen(null)} onChanged={() => void load()} />
      )}
    </PageFrame>
  );
}

function SkillModal({ id, onClose, onChanged }: { id: string; onClose: () => void; onChanged: () => void }) {
  const [skill, setSkill] = useState<SkillDetail | null>(null);
  const [version, setVersion] = useState<number | null>(null);
  const [editing, setEditing] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    api<SkillDetail>(`/skills/${id}`).then(setSkill, (e) => setError(String(e)));
  }, [id]);

  async function attempt(action: () => Promise<SkillDetail | void>) {
    setError("");
    try {
      const s = await action();
      if (s) setSkill(s);
      onChanged();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : String(e));
    }
  }

  if (editing && skill)
    return (
      <SkillEditor
        skill={skill}
        onClose={() => setEditing(false)}
        onSaved={(s) => {
          setSkill(s);
          onChanged();
        }}
      />
    );

  const shown = skill?.versions.find((v) => v.number === (version ?? skill.current_version));
  const mine = skill?.scope === "personal";
  return (
    <Modal title={skill?.name ?? "Procedimento"} onClose={onClose}>
      {skill && shown && (
        <div className="space-y-4 text-sm">
          <p className="text-muted-foreground">{shown.description}</p>
          <pre className="rounded-lg bg-secondary p-3 text-xs whitespace-pre-wrap">{shown.body}</pre>
          {skill.files.length > 0 && (
            <p className="text-xs text-muted-foreground">Ficheiros: {skill.files.join(", ")}</p>
          )}
          {shown.source && <p className="text-xs text-muted-foreground">Origem: {shown.source}</p>}
          {skill.versions.length > 1 && (
            <label className="flex items-center gap-2 text-xs text-muted-foreground">
              Versão
              <select
                className="rounded-md border border-input bg-transparent px-2 py-1"
                value={shown.number}
                onChange={(e) => setVersion(Number(e.target.value))}
              >
                {skill.versions.map((v) => (
                  <option key={v.number} value={v.number}>
                    v{v.number} · {ago(v.created_at)}
                  </option>
                ))}
              </select>
            </label>
          )}
          {error && <p className="text-destructive">{error}</p>}
          {mine && (
            <div className="flex flex-wrap justify-end gap-2">
              <ConfirmButton
                variant="ghost"
                size="sm"
                className="text-destructive"
                confirmLabel="Apagar todas as versões?"
                onConfirm={() =>
                  void attempt(async () => {
                    await remove(`/skills/${skill.id}`);
                    onClose();
                  })
                }
              >
                Apagar
              </ConfirmButton>
              <Button
                variant="ghost"
                size="sm"
                onClick={() =>
                  void attempt(() =>
                    patch<SkillDetail>(`/skills/${skill.id}`, {
                      status: skill.status === "active" ? "archived" : "active",
                    }),
                  )
                }
              >
                {skill.status === "active" ? "Arquivar" : "Reativar"}
              </Button>
              {!skill.proposed && (
                <Button
                  variant="outline"
                  size="sm"
                  onClick={() =>
                    void attempt(async () => {
                      await post(`/skills/${skill.id}/propose`, {});
                      setSkill({ ...skill, proposed: true });
                    })
                  }
                >
                  Propor à organização
                </Button>
              )}
              <Button size="sm" onClick={() => setEditing(true)}>
                Editar
              </Button>
            </div>
          )}
        </div>
      )}
    </Modal>
  );
}

function SkillEditor({
  skill,
  onClose,
  onSaved,
}: {
  skill?: SkillDetail;
  onClose: () => void;
  onSaved: (s: SkillDetail) => void;
}) {
  const [name, setName] = useState(skill?.name ?? "");
  const [description, setDescription] = useState(skill?.description ?? "Quando ");
  const [body, setBody] = useState(skill?.body ?? "1. ");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function save() {
    setBusy(true);
    setError("");
    try {
      const data = { name, description, body };
      const s = skill ? await patch<SkillDetail>(`/skills/${skill.id}`, data) : await post<SkillDetail>("/skills", data);
      onSaved(s);
      onClose();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : String(e));
      setBusy(false);
    }
  }

  return (
    <Modal title={skill ? "Editar procedimento" : "Novo procedimento"} onClose={onClose}>
      <div className="space-y-3 text-sm">
        <label className="block space-y-1.5">
          <span className="text-muted-foreground">Nome</span>
          <input className={field} value={name} maxLength={60} onChange={(e) => setName(e.target.value)} />
        </label>
        <label className="block space-y-1.5">
          <span className="text-muted-foreground">Quando se usa</span>
          <input
            className={field}
            value={description}
            maxLength={200}
            onChange={(e) => setDescription(e.target.value)}
          />
        </label>
        <label className="block space-y-1.5">
          <span className="text-muted-foreground">Passos</span>
          <textarea
            className={`${field} min-h-56 resize-y font-mono text-xs`}
            value={body}
            maxLength={6000}
            onChange={(e) => setBody(e.target.value)}
          />
        </label>
        <p className="text-xs text-muted-foreground">
          Nunca escrevas palavras-passe, códigos ou números de conta: o BAIO recusa guardar.
        </p>
        {error && <p className="text-destructive">{error}</p>}
        <div className="flex justify-end gap-2">
          <Button variant="ghost" onClick={onClose}>
            Cancelar
          </Button>
          <Button disabled={busy || name.length < 3 || description.length < 8 || body.length < 20} onClick={() => void save()}>
            Guardar
          </Button>
        </div>
      </div>
    </Modal>
  );
}
