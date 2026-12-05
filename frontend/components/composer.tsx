"use client";

/** Where the question is written (the wey frontend's input, shaped like Claude's). */

import { ArrowUp, Plus, Square } from "lucide-react";
import { useEffect, useRef, useState } from "react";

import { Button } from "@/components/ui/button";

export function Composer({
  onSend,
  onStop,
  busy = false,
  placeholder = "Como posso ajudar hoje?",
  autoFocus = true,
}: {
  onSend: (text: string) => void;
  onStop?: () => void;
  busy?: boolean;
  placeholder?: string;
  autoFocus?: boolean;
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
      <div className="flex items-center justify-between px-2.5 pb-2.5">
        <Button
          variant="ghost"
          size="icon"
          disabled
          title="Anexos: em breve"
          className="size-8 rounded-lg border border-input text-muted-foreground"
        >
          <Plus className="size-4" />
        </Button>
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
  );
}
