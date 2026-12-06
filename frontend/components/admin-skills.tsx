"use client";

/**
 * The organisation's procedures (administrators): the queue of personal ones
 * proposed to the organisation (approve, maybe edited to be generic, and sign;
 * or reject), installing from GitHub or skills.sh, and the ones in use
 * (archive or reactivate). Only signed ones reach the agent.
 */

import { useCallback, useEffect, useState } from "react";

import { field } from "@/components/page-frame";
import { SkillProposalCard } from "@/components/skill-proposal";
import { Button } from "@/components/ui/button";
import { api, ApiError, patch, post, type Skill, type SkillProposal } from "@/lib/api";

interface Installed {
  installed: Skill[];
  choices: string[];
}

export function AdminSkills() {
  const [queue, setQueue] = useState<SkillProposal[]>([]);
  const [org, setOrg] = useState<Skill[]>([]);
  const [source, setSource] = useState("");
  const [choices, setChoices] = useState<string[]>([]);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    const [q, o] = await Promise.all([api<SkillProposal[]>("/admin/skills/queue"), api<Skill[]>("/skills/org")]);
    setQueue(q);
    setOrg(o);
  }, []);

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- loading data from the API
    void load();
  }, [load]);

  async function install(pick?: string) {
    setBusy(true);
    setError("");
    setMessage("");
    try {
      const r = await post<Installed>("/admin/skills/install", { source, pick });
      if (r.choices.length) setChoices(r.choices);
      else {
        setChoices([]);
        setSource("");
        setMessage(`Instalado: ${r.installed.map((s) => s.name).join(", ")}`);
        await load();
      }
    } catch (e) {
      setError(e instanceof ApiError ? e.message : String(e));
    }
    setBusy(false);
  }

  return (
    <div className="space-y-8 text-sm">
      <section>
        <h2 className="mb-2 font-medium">Propostos à organização</h2>
        {queue.length === 0 && <p className="text-muted-foreground">Nenhum à espera.</p>}
        {queue.map((p) => (
          <SkillProposalCard
            key={p.id}
            proposal={p}
            approvePath={`/admin/skills/queue/${p.id}`}
            onDone={() => void load()}
          />
        ))}
      </section>

      <section className="space-y-2">
        <h2 className="font-medium">Instalar de um endereço</h2>
        <p className="text-muted-foreground">
          Um repositório ou pasta do GitHub, um SKILL.md, uma página do skills.sh ou owner/repo. É verificado antes de ficar
          disponível a todos.
        </p>
        <div className="flex gap-2">
          <input
            className={field}
            placeholder="https://github.com/…"
            value={source}
            onChange={(e) => setSource(e.target.value)}
          />
          <Button disabled={busy || source.trim().length < 3} onClick={() => void install()}>
            Instalar
          </Button>
        </div>
        {choices.length > 0 && (
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-muted-foreground">Este repositório tem vários. Qual?</span>
            {[...choices, "all"].map((c) => (
              <Button key={c} size="sm" variant="outline" disabled={busy} onClick={() => void install(c)}>
                {c === "all" ? "Todos" : c}
              </Button>
            ))}
          </div>
        )}
        {message && <p className="text-muted-foreground">{message}</p>}
        {error && <p className="text-destructive">{error}</p>}
      </section>

      <section>
        <h2 className="mb-2 font-medium">Da organização</h2>
        <ul className="divide-y divide-border">
          {org.map((s) => (
            <li key={s.id} className="flex items-center gap-3 py-2.5">
              <span className="min-w-0 flex-1">
                <span className="block">{s.name}</span>
                <span className="block truncate text-xs text-muted-foreground">{s.description}</span>
              </span>
              <span className="text-xs text-muted-foreground">
                v{s.current_version} · {s.uses} usos{!s.signed && " · sem assinatura"}
              </span>
              <Button
                size="sm"
                variant="ghost"
                onClick={() =>
                  void patch(`/admin/skills/${s.id}`, { status: s.status === "active" ? "archived" : "active" }).then(
                    load,
                  )
                }
              >
                {s.status === "active" ? "Arquivar" : "Reativar"}
              </Button>
            </li>
          ))}
        </ul>
      </section>
    </div>
  );
}
