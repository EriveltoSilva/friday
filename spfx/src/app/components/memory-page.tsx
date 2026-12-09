/**
 * What the BAIO knows about me: the facts it learned in conversations or
 * that I wrote. I can add, correct, pin (always remembered), forget one, or
 * forget everything (#/memoria). Sensitive data (accounts, cards, NIF) is refused.
 * Facts learned after reading others' words (an email, a page) wait for review:
 * the BAIO doesn't use them until I trust them.
 */

import { Check, Pencil, Pin, PinOff, ShieldAlert, ShieldCheck, Sparkles, Trash2, X } from "lucide-react";
import { useEffect, useState } from "react";

import type { ReactNode } from "react";

import type { Memory } from "../../api/types";
import { messageOf } from "../../core/errors";
import { cn } from "../lib/utils";
import { useApp } from "./app-shell";
import { field, PageFrame } from "./page-frame";
import { Button } from "./ui/button";
import { ConfirmButton } from "./ui/confirm";

const CATEGORIES: Record<Memory["category"], string> = {
  preferencia: "Preferência",
  funcao: "Função",
  projeto: "Projeto",
  pessoa: "Pessoa",
  outro: "Outro",
};

export function MemoryPage() {
  const { api } = useApp();
  const [memories, setMemories] = useState<Memory[] | null>(null);
  const [content, setContent] = useState("");
  const [category, setCategory] = useState<Memory["category"]>("outro");
  const [error, setError] = useState("");

  const load = (): Promise<void> => api.listMemories().then(setMemories, () => setMemories([]));

  useEffect(() => {
    void load();
  }, [api]);

  async function attempt(action: () => Promise<unknown>) {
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

  async function add() {
    const text = content.trim();
    if (text.length < 2) return;
    if (await attempt(() => api.addMemory(text, category))) setContent("");
  }

  return (
    <PageFrame
      title="O que o BAIO sabe sobre mim"
      actions={
        !!memories?.length && (
          <ConfirmButton
            variant="ghost"
            size="sm"
            className="text-muted-foreground"
            confirmLabel="Esquecer tudo? Confirmar"
            onConfirm={() => void attempt(() => api.forgetAllMemories())}
          >
            <Trash2 className="size-4" />
            Esquecer tudo
          </ConfirmButton>
        )
      }
    >
      <p className="mb-6 text-sm text-muted-foreground">
        O BAIO lembra-se do que é útil para te ajudar melhor: como gostas das respostas, a tua função, os teus
        projetos e as pessoas com quem trabalhas. Nunca guarda dados sensíveis (contas, cartões, NIF, saúde, vida
        pessoal). Os factos fixados são sempre lembrados. O que aprendeu depois de ler um email, uma página ou
        o teu Microsoft 365 fica <strong>por rever</strong>: só o usa quando confiares.
      </p>

      <div className="mb-6 flex flex-col gap-2 sm:flex-row">
        <input
          className={field}
          value={content}
          maxLength={500}
          placeholder="Algo que o BAIO deve saber, ex.: prefiro respostas curtas"
          onChange={(e) => setContent(e.target.value)}
          onKeyDown={(e) => e.key === "Enter" && void add()}
        />
        <select
          className={cn(field, "sm:w-40")}
          value={category}
          onChange={(e) => setCategory(e.target.value as Memory["category"])}
        >
          {Object.entries(CATEGORIES).map(([k, v]) => (
            <option key={k} value={k}>
              {v}
            </option>
          ))}
        </select>
        <Button onClick={() => void add()} disabled={content.trim().length < 2}>
          Adicionar
        </Button>
      </div>
      {error && <p className="mb-4 text-sm text-destructive">{error}</p>}

      {memories?.length === 0 && (
        <p className="text-sm text-muted-foreground">Ainda não sei nada sobre ti. Vou aprendendo nas conversas.</p>
      )}
      <ul className="space-y-2">
        {memories
          ?.slice()
          .sort((a, b) => Number(b.trust === "untrusted") - Number(a.trust === "untrusted"))
          .map((m) => (
            <MemoryItem key={m.id} memory={m} attempt={attempt} />
          ))}
      </ul>
    </PageFrame>
  );
}

function MemoryItem({ memory: m, attempt }: { memory: Memory; attempt: (a: () => Promise<unknown>) => Promise<boolean> }) {
  const { api } = useApp();
  const [editing, setEditing] = useState(false);
  const [text, setText] = useState(m.content);

  async function save() {
    if (await attempt(() => api.patchMemory(m.id, { content: text.trim() }))) setEditing(false);
  }

  return (
    <li
      className={cn(
        "group flex items-start gap-3 rounded-xl border px-4 py-3",
        m.trust === "untrusted" ? "border-amber-500/50 bg-amber-500/5" : "border-border",
      )}
    >
      <div className="min-w-0 flex-1">
        {editing ? (
          <input
            autoFocus
            className={field}
            value={text}
            maxLength={500}
            onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter") void save();
              if (e.key === "Escape") setEditing(false);
            }}
          />
        ) : (
          <p className="text-sm">{m.content}</p>
        )}
        <div className="mt-1 flex items-center gap-2 text-xs text-muted-foreground">
          <span className="rounded-full bg-secondary px-2 py-0.5">{CATEGORIES[m.category] ?? m.category}</span>
          {m.learned && (
            <span className="flex items-center gap-1" title="Aprendido numa conversa">
              <Sparkles className="size-3" />
              aprendido
            </span>
          )}
          {m.trust === "untrusted" && (
            <span
              className="flex items-center gap-1 text-amber-600 dark:text-amber-400"
              title="Aprendido depois de ler conteúdo de fora: não é usado até confiares"
            >
              <ShieldAlert className="size-3" />
              por rever
            </span>
          )}
          <span>{new Date(m.updated_at).toLocaleDateString("pt-PT")}</span>
        </div>
      </div>
      <div className="flex items-center gap-0.5">
        {editing ? (
          <>
            <IconButton title="Guardar" onClick={() => void save()}>
              <Check className="size-4" />
            </IconButton>
            <IconButton title="Cancelar" onClick={() => {
                setEditing(false);
                setText(m.content);
              }}>
              <X className="size-4" />
            </IconButton>
          </>
        ) : (
          <>
            {m.trust === "untrusted" && (
              <IconButton
                title="Confiar (o BAIO passa a usá-lo)"
                onClick={() => void attempt(() => api.patchMemory(m.id, { trust: "trusted" }))}
              >
                <ShieldCheck className="size-4" />
              </IconButton>
            )}
            <IconButton
              title={m.pinned ? "Desafixar" : "Fixar (lembrar sempre)"}
              active={m.pinned}
              onClick={() => void attempt(() => api.patchMemory(m.id, { pinned: !m.pinned }))}
            >
              {m.pinned ? <PinOff className="size-4" /> : <Pin className="size-4" />}
            </IconButton>
            <IconButton title="Corrigir" onClick={() => setEditing(true)}>
              <Pencil className="size-4" />
            </IconButton>
            <IconButton title="Esquecer" onClick={() => void attempt(() => api.deleteMemory(m.id))}>
              <Trash2 className="size-4" />
            </IconButton>
          </>
        )}
      </div>
    </li>
  );
}

function IconButton({
  title,
  onClick,
  active,
  children,
}: {
  title: string;
  onClick: () => void;
  active?: boolean;
  children: ReactNode;
}) {
  return (
    <button
      type="button"
      title={title}
      aria-label={title}
      onClick={onClick}
      className={cn(
        "flex size-7 items-center justify-center rounded-md transition-colors hover:bg-accent hover:text-foreground",
        active ? "text-brand" : "text-muted-foreground",
      )}
    >
      {children}
    </button>
  );
}
