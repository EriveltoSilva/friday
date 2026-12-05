"use client";

/**
 * Where the question is written (the wey frontend's input, shaped like
 * Claude's): attachments (soon), the microphone (a voice conversation,
 * hooks/use-voice), the model, and send / stop.
 */

import { ArrowUp, Check, ChevronDown, Loader2, Lock, Mic, Plus, Square } from "lucide-react";
import { useEffect, useRef, useState } from "react";

import { useApp } from "@/components/app-shell";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import type { Voice } from "@/hooks/use-voice";

const VOICE_LABEL = {
  listening: "A ouvir",
  thinking: "A pensar",
  speaking: "A falar",
  idle: "A ouvir",
} as const;

export function Composer({
  onSend,
  onStop,
  busy = false,
  voice,
  placeholder = "Como posso ajudar hoje?",
  autoFocus = true,
  model,
  onModel,
}: {
  onSend: (text: string) => void;
  onStop?: () => void;
  busy?: boolean;
  voice?: Voice;
  placeholder?: string;
  autoFocus?: boolean;
  model?: string | null; // the model in use (default: the app's)
  onModel?: (id: string) => void;
}) {
  const [text, setText] = useState("");
  const input = useRef<HTMLTextAreaElement>(null);

  // grow with the text, up to a limit
  useEffect(() => {
    const el = input.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 240)}px`;
  }, [text]);

  useEffect(() => {
    if (!busy && autoFocus) input.current?.focus();
  }, [busy, autoFocus]);

  const send = () => {
    const t = text.trim();
    if (!t || busy) return;
    onSend(t);
    setText("");
  };

  return (
    <div className="rounded-2xl border border-input bg-card shadow-lg shadow-black/20 transition-colors focus-within:border-brand/40">
      <textarea
        ref={input}
        value={text}
        onChange={(e) => setText(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
            e.preventDefault();
            send();
          }
        }}
        placeholder={placeholder}
        rows={1}
        className="scrollbar-hide block max-h-60 w-full resize-none bg-transparent px-4 pt-4 pb-2 text-[15px] leading-6 outline-none placeholder:text-muted-foreground"
      />
      <div className="flex items-center gap-1.5 px-2.5 pb-2.5">
        <Button
          variant="ghost"
          size="icon"
          disabled
          title="Anexos: em breve"
          className="size-8 rounded-lg border border-input text-muted-foreground"
        >
          <Plus className="size-4" />
        </Button>
        {voice && <MicButton voice={voice} />}

        <div className="ml-auto flex items-center gap-1.5">
          <ModelPicker model={model} onModel={onModel} />
          {busy && onStop ? (
            <Button size="icon" onClick={onStop} title="Parar" className="size-8 rounded-lg">
              <Square className="size-3.5 fill-current" />
            </Button>
          ) : (
            <Button
              size="icon"
              onClick={send}
              disabled={!text.trim() || busy}
              title="Enviar"
              className="size-8 rounded-lg bg-brand text-sidebar-primary-foreground hover:bg-brand/85"
            >
              <ArrowUp className="size-4" />
            </Button>
          )}
        </div>
      </div>
    </div>
  );
}

/** Start / end a voice conversation; while it's on, says what the assistant is doing. */
function MicButton({ voice }: { voice: Voice }) {
  if (voice.status === "off") {
    return (
      <Button
        variant="ghost"
        size="icon"
        onClick={voice.toggle}
        title="Falar com o Jarvis"
        className="size-8 rounded-lg text-muted-foreground hover:text-foreground"
      >
        <Mic className="size-4" />
      </Button>
    );
  }
  const connecting = voice.status === "connecting";
  return (
    <button
      onClick={voice.toggle}
      title="Terminar a conversa de voz"
      className="flex h-8 items-center gap-2 rounded-lg bg-brand/15 px-2.5 text-xs font-medium text-brand transition-colors hover:bg-brand/25"
    >
      {connecting ? (
        <Loader2 className="size-4 animate-spin" />
      ) : (
        <span className="relative flex size-2.5">
          <span className="absolute inline-flex h-full w-full animate-ping rounded-full bg-brand opacity-60" />
          <span className="relative inline-flex size-2.5 rounded-full bg-brand" />
        </span>
      )}
      {connecting ? "A ligar..." : VOICE_LABEL[voice.state ?? "listening"]}
      <Square className="size-3 fill-current opacity-70" />
    </button>
  );
}

/** The model: the one in use; the others can be chosen if their key is on the server. */
function ModelPicker({ model, onModel }: { model?: string | null; onModel?: (id: string) => void }) {
  const app = useApp();
  const { models } = app;
  const pick = onModel ?? app.setModel;
  const id = model ?? app.model;
  const current = models.find((m) => m.id === id) ?? models.find((m) => m.default);
  if (!current) return null;
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <button className="flex h-8 items-center gap-1 rounded-lg px-2 text-sm text-muted-foreground transition-colors hover:bg-accent hover:text-foreground">
          {current.name}
          <ChevronDown className="size-3.5" />
        </button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-64">
        <DropdownMenuLabel className="text-xs font-normal text-muted-foreground">Modelo</DropdownMenuLabel>
        <DropdownMenuSeparator />
        {models.map((m) => (
          <DropdownMenuItem
            key={m.id}
            disabled={!m.available}
            onSelect={() => m.id !== current.id && pick(m.id)}
            className="items-start gap-2 py-2"
          >
            <div className="flex-1">
              <div className="text-sm">{m.name}</div>
              {m.description && <div className="text-xs text-muted-foreground">{m.description}</div>}
            </div>
            {m.id === current.id ? (
              <Check className="mt-0.5 size-4 text-brand" />
            ) : (
              !m.available && <Lock className="mt-0.5 size-3.5 text-muted-foreground" />
            )}
          </DropdownMenuItem>
        ))}
      </DropdownMenuContent>
    </DropdownMenu>
  );
}
