"use client";

/**
 * "Aprendi um procedimento — validar o aprendizado?": the card under the answer the
 * agent learned from. Approve saves it and the agent follows it from then on; edit
 * first if a step is off; reject discards it, leaving nothing behind.
 */

import { GraduationCap } from "lucide-react";
import { useState } from "react";

import { field } from "@/components/page-frame";
import { Button } from "@/components/ui/button";
import { ApiError, post, type SkillProposal } from "@/lib/api";

const RISK: Record<string, string> = { read: "só lê", write: "altera", irreversible: "pede confirmação" };

export function SkillProposalCard({
  proposal,
  onDone,
  approvePath = `/skills/proposals/${proposal.id}`,
}: {
  proposal: SkillProposal;
  onDone: (approved: boolean) => void;
  approvePath?: string;
}) {
  const [editing, setEditing] = useState(false);
  const [name, setName] = useState(proposal.name);
  const [description, setDescription] = useState(proposal.description);
  const [body, setBody] = useState(proposal.body);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function decide(approve: boolean) {
    setBusy(true);
    setError("");
    try {
      if (approve) await post(`${approvePath}/approve`, editing ? { name, description, body } : {});
      else await post(`${approvePath}/reject`, {});
      onDone(approve);
    } catch (e) {
      setError(e instanceof ApiError ? e.message : String(e));
      setBusy(false);
    }
  }

  const title =
    proposal.kind === "org"
      ? `Proposto à organização${proposal.proposed_by ? ` por ${proposal.proposed_by}` : ""}`
      : proposal.kind === "update"
        ? "Aprendi a melhorar um procedimento — validar o aprendizado?"
        : "Aprendi um procedimento — validar o aprendizado?";

  return (
    <div className="mt-3 rounded-xl border border-brand/30 bg-brand/5 p-3 text-sm">
      <div className="flex items-start gap-2">
        <GraduationCap className="mt-0.5 size-4 shrink-0 text-brand" />
        <div className="min-w-0 flex-1 space-y-2">
          <p className="font-medium">{title}</p>
          {editing ? (
            <>
              <input className={field} value={name} maxLength={60} onChange={(e) => setName(e.target.value)} />
              <input
                className={field}
                value={description}
                maxLength={200}
                onChange={(e) => setDescription(e.target.value)}
              />
              <textarea
                className={`${field} min-h-40 resize-y font-mono text-xs`}
                value={body}
                maxLength={6000}
                onChange={(e) => setBody(e.target.value)}
              />
            </>
          ) : (
            <>
              <div>
                <p>{proposal.name}</p>
                <p className="text-xs text-muted-foreground">{proposal.description}</p>
              </div>
              {proposal.current_body && (
                <details className="text-xs text-muted-foreground">
                  <summary className="cursor-pointer">Como estava</summary>
                  <pre className="mt-1 whitespace-pre-wrap">{proposal.current_body}</pre>
                </details>
              )}
              <pre className="rounded-lg bg-background/60 p-2 text-xs whitespace-pre-wrap">{proposal.body}</pre>
              {proposal.tools.length > 0 && (
                <p className="text-xs text-muted-foreground">
                  Ferramentas: {proposal.tools.map((t) => `${t.name} (${RISK[t.risk] ?? t.risk})`).join(", ")}
                </p>
              )}
              <p className="text-xs text-muted-foreground">
                Se aprovares, o BAIO segue estes passos em pedidos parecidos. Se rejeitares, não fica nada.
              </p>
            </>
          )}
          {error && <p className="text-destructive">{error}</p>}
        </div>
      </div>
      <div className="mt-3 flex justify-end gap-2">
        <Button variant="ghost" size="sm" disabled={busy} onClick={() => void decide(false)}>
          Rejeitar
        </Button>
        {!editing && (
          <Button variant="outline" size="sm" disabled={busy} onClick={() => setEditing(true)}>
            Editar e aprovar
          </Button>
        )}
        <Button size="sm" disabled={busy} onClick={() => void decide(true)}>
          Aprovar
        </Button>
      </div>
    </div>
  );
}
