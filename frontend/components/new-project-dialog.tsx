"use client";

/** A new project, in a dialog: a name and, optionally, what it is about. Then it opens. */

import { FolderOpen } from "lucide-react";
import { useRouter } from "next/navigation";
import { useState } from "react";

import { useApp } from "@/components/app-shell";
import { field } from "@/components/page-frame";
import { Button } from "@/components/ui/button";
import { Modal } from "@/components/ui/modal";
import { post, type Project } from "@/lib/api";
import { cn } from "@/lib/utils";

export function NewProjectDialog({ onClose }: { onClose: () => void }) {
  const router = useRouter();
  const { reloadProjects } = useApp();
  const [name, setName] = useState("");
  const [description, setDescription] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function create(e: React.FormEvent) {
    e.preventDefault();
    if (!name.trim()) return;
    setBusy(true);
    setError("");
    try {
      const p = await post<Project>("/projects", { name: name.trim(), description: description.trim() });
      await reloadProjects();
      onClose();
      router.push(`/projeto/${p.id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
      setBusy(false);
    }
  }

  return (
    <Modal title="Novo projeto" onClose={onClose}>
      <form onSubmit={create} className="space-y-5">
        <label className="block space-y-2">
          <span className="text-sm font-medium">Nome</span>
          <div className="relative">
            <span className="absolute top-1/2 left-2 flex size-7 -translate-y-1/2 items-center justify-center rounded-md bg-secondary text-muted-foreground">
              <FolderOpen className="size-4" />
            </span>
            <input
              autoFocus
              className={cn(field, "py-2.5 pl-11")}
              value={name}
              maxLength={120}
              placeholder="Ex.: Plano de lançamento do T3"
              onChange={(e) => setName(e.target.value)}
            />
          </div>
        </label>
        <label className="block space-y-2">
          <span className="text-sm font-medium">
            Em que queres trabalhar? <span className="font-normal text-muted-foreground">(opcional)</span>
          </span>
          <textarea
            className={`${field} min-h-24 resize-y`}
            value={description}
            maxLength={2000}
            placeholder="Os objetivos, o assunto, o que o BAIO deve saber..."
            onChange={(e) => setDescription(e.target.value)}
          />
        </label>
        {error && <p className="text-sm text-destructive">{error}</p>}
        <div className="flex justify-end gap-2">
          <Button type="button" variant="secondary" onClick={onClose}>
            Cancelar
          </Button>
          <Button type="submit" disabled={!name.trim() || busy}>
            Criar projeto
          </Button>
        </div>
      </form>
    </Modal>
  );
}
