"use client";

/**
 * An answer of the assistant, and what goes under it: the web pages it used,
 * the tools it ran, and the actions (copy, read out loud, 👍/👎, answer again).
 * Also the card where the user says yes or no to an irreversible tool.
 */

import {
  AlertTriangle,
  Check,
  Copy,
  Globe,
  Mic,
  RotateCcw,
  Square,
  ThumbsDown,
  ThumbsUp,
  Volume2,
  Wrench,
  X,
} from "lucide-react";
import { useEffect, useState } from "react";

import { Markdown } from "@/components/markdown";
import { Button } from "@/components/ui/button";
import type { Pending, Source, ToolUse } from "@/lib/api";
import { canSpeak, speak, stopSpeaking } from "@/lib/speech";
import { cn } from "@/lib/utils";

/** "said, not written" */
export function VoiceMark() {
  return (
    <span title="Dito por voz" className="flex items-center gap-1 text-xs text-muted-foreground">
      <Mic className="size-3" />
      por voz
    </span>
  );
}

export function Answer({
  content,
  sources = [],
  tools = [],
  voice,
  onRetry,
  rating,
  onRate,
}: {
  content: string;
  sources?: Source[];
  tools?: ToolUse[];
  voice?: boolean;
  onRetry?: () => void; // only on the last answer
  rating?: number | null;
  onRate?: (rating: number) => void; // 1, -1, or 0 to take it back
}) {
  return (
    <div className="group/answer text-[15px]">
      {voice && (
        <div className="mb-1">
          <VoiceMark />
        </div>
      )}
      <ToolChips tools={tools} />
      <Markdown content={content} />
      <Sources sources={sources} />
      <AnswerActions content={content} onRetry={onRetry} rating={rating} onRate={onRate} />
    </div>
  );
}

export function ToolChips({ tools }: { tools: ToolUse[] }) {
  if (!tools.length) return null;
  return (
    <div className="mb-2 flex flex-wrap gap-1.5">
      {tools.map((t, i) => (
        <span
          key={i}
          title={t.name}
          className={cn(
            "flex max-w-full items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-xs",
            t.status === "done" ? "border-border text-muted-foreground" : "border-destructive/30 text-destructive/90",
          )}
        >
          {t.status === "done" ? <Wrench className="size-3 shrink-0" /> : <X className="size-3 shrink-0" />}
          <span className="truncate">{t.label}</span>
        </span>
      ))}
    </div>
  );
}

/**
 * A request with several steps, while it runs: each step in plain words, done or not,
 * and that it's still working. One step stays a chip (ToolChips).
 */
export function ProgressCard({ tools, working }: { tools: ToolUse[]; working: boolean }) {
  if (tools.length < 2) return <ToolChips tools={tools} />;
  return (
    <div className="mb-3 rounded-xl border border-border bg-muted/30 px-3 py-2 text-sm" role="status" aria-live="polite">
      <p className="mb-1.5 text-xs font-medium text-muted-foreground">
        {working ? `A tratar do pedido: passo ${tools.length + 1}` : `Pedido com ${tools.length} passos`}
      </p>
      <ol className="space-y-1">
        {tools.map((t, i) => (
          <li key={i} className={cn("flex items-start gap-2", t.status !== "done" && "text-destructive/90")}>
            {t.status === "done" ? (
              <Check className="mt-0.5 size-3.5 shrink-0 text-brand" />
            ) : (
              <X className="mt-0.5 size-3.5 shrink-0" />
            )}
            <span>{t.label}</span>
          </li>
        ))}
        {working && (
          <li className="flex items-center gap-2 text-muted-foreground">
            <span className="size-3.5 shrink-0 animate-spin rounded-full border-2 border-brand/30 border-t-brand" />
            <span>a continuar…</span>
          </li>
        )}
      </ol>
    </div>
  );
}

function Sources({ sources }: { sources: Source[] }) {
  if (!sources.length) return null;
  return (
    <div className="mt-3 flex flex-wrap gap-2">
      {sources.slice(0, 6).map((s) => (
        <a
          key={s.url}
          href={s.url}
          target="_blank"
          rel="noreferrer"
          className="flex max-w-56 items-center gap-1.5 rounded-full border border-border px-2.5 py-1 text-xs text-muted-foreground hover:border-brand/40 hover:text-foreground"
        >
          <Globe className="size-3 shrink-0" />
          <span className="truncate">{s.title}</span>
        </a>
      ))}
    </div>
  );
}

function Action({ title, onClick, children }: { title: string; onClick: () => void; children: React.ReactNode }) {
  return (
    <button
      type="button"
      title={title}
      aria-label={title}
      onClick={onClick}
      className="flex size-7 items-center justify-center rounded-md text-muted-foreground transition-colors hover:bg-accent hover:text-foreground"
    >
      {children}
    </button>
  );
}

/** Copy, read out loud, 👍/👎 (the admin's Qualidade tab counts them), answer again. */
export function AnswerActions({
  content,
  onRetry,
  rating,
  onRate,
}: {
  content: string;
  onRetry?: () => void;
  rating?: number | null;
  onRate?: (rating: number) => void;
}) {
  const [copied, setCopied] = useState(false);
  const [speaking, setSpeaking] = useState(false);

  useEffect(() => {
    if (!copied) return;
    const t = window.setTimeout(() => setCopied(false), 1500);
    return () => window.clearTimeout(t);
  }, [copied]);

  useEffect(() => () => {
    if (speaking) stopSpeaking();
  }, [speaking]);

  return (
    <div
      className={cn(
        "mt-2 -ml-1.5 flex items-center gap-0.5 transition-opacity",
        // the last answer always shows them; the others on hover
        onRetry ? "opacity-100" : "opacity-0 group-hover/answer:opacity-100 focus-within:opacity-100",
      )}
    >
      {content && (
        <Action
          title={copied ? "Copiado" : "Copiar"}
          onClick={() => navigator.clipboard.writeText(content).then(() => setCopied(true), () => {})}
        >
          {copied ? <Check className="size-4 text-brand" /> : <Copy className="size-4" />}
        </Action>
      )}
      {content && canSpeak() && (
        <Action
          title={speaking ? "Parar a leitura" : "Ler em voz alta"}
          onClick={() => {
            if (speaking) stopSpeaking();
            else {
              setSpeaking(true);
              speak(content, () => setSpeaking(false));
            }
          }}
        >
          {speaking ? <Square className="size-3.5 fill-current" /> : <Volume2 className="size-4" />}
        </Action>
      )}
      {onRate && (
        <>
          <Action title={rating === 1 ? "Retirar o «boa resposta»" : "Boa resposta"} onClick={() => onRate(rating === 1 ? 0 : 1)}>
            <ThumbsUp className={cn("size-4", rating === 1 && "fill-current text-brand")} />
          </Action>
          <Action title={rating === -1 ? "Retirar o «má resposta»" : "Má resposta"} onClick={() => onRate(rating === -1 ? 0 : -1)}>
            <ThumbsDown className={cn("size-4", rating === -1 && "fill-current text-destructive")} />
          </Action>
        </>
      )}
      {onRetry && (
        <Action title="Responder outra vez" onClick={onRetry}>
          <RotateCcw className="size-4" />
        </Action>
      )}
    </div>
  );
}

/** The agent wants to do something that can't be undone: the user decides. */
export function ConfirmCard({
  pending,
  busy,
  onAnswer,
}: {
  pending: Pick<Pending, "label" | "name">;
  busy: boolean;
  onAnswer: (approve: boolean) => void;
}) {
  return (
    <div className="mt-3 rounded-xl border border-amber-500/30 bg-amber-500/5 p-3">
      <div className="flex items-start gap-2 text-sm">
        <AlertTriangle className="mt-0.5 size-4 shrink-0 text-amber-500" />
        <div className="min-w-0 flex-1">
          <p className="font-medium">Preciso da tua confirmação</p>
          <p className="mt-0.5 text-muted-foreground">{pending.label}</p>
          <p className="mt-0.5 text-xs text-muted-foreground">Esta ação não se pode desfazer.</p>
        </div>
      </div>
      <div className="mt-3 flex justify-end gap-2">
        <Button variant="ghost" size="sm" disabled={busy} onClick={() => onAnswer(false)}>
          Recusar
        </Button>
        <Button size="sm" disabled={busy} onClick={() => onAnswer(true)}>
          Confirmar
        </Button>
      </div>
    </div>
  );
}
