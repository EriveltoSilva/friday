"use client";

/**
 * A conversation: its messages, the answer streaming in, and the composer.
 *
 * While the assistant answers, the ring beside the answer thinks (nothing
 * yet) and then speaks (a pulse for every piece of text that arrives).
 * A voice conversation here knows the conversation so far, and every turn
 * of it is saved and shows up in the list, marked with a microphone.
 */

import { Globe, Mic } from "lucide-react";
import { useParams, useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";

import { useApp } from "@/components/app-shell";
import { Composer } from "@/components/composer";
import { Markdown } from "@/components/markdown";
import { Ring } from "@/components/ring";
import { SidebarTrigger } from "@/components/ui/sidebar";
import { VoiceCaptions } from "@/components/voice-captions";
import { useVoice } from "@/hooks/use-voice";
import { ApiError, api, ask, type Chat, type Message, PENDING, post, type Source, type VoiceSaved } from "@/lib/api";

interface Draft {
  content: string;
  pulse: number; // pieces received so far
  error?: string;
}

export function ChatRoom() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const { touchChat } = useApp();
  const [chat, setChat] = useState<Chat | null>(null);
  const [messages, setMessages] = useState<Message[] | null>(null);
  const [draft, setDraft] = useState<Draft | null>(null);
  const abort = useRef<AbortController | null>(null);
  const bottom = useRef<HTMLDivElement>(null);
  const stick = useRef(true); // follow the answer unless the user scrolled up
  const saveTurn = useCallback(
    async (user: string, assistant: string) => {
      const saved = await post<VoiceSaved>(`/chats/${id}/voice`, { user, assistant });
      stick.current = true;
      setMessages((m) => [...(m ?? []), ...saved.messages]);
      setChat((c) => c && { ...c, title: saved.title });
      touchChat({ id, title: saved.title });
    },
    [id, touchChat],
  );
  const voice = useVoice({ chatId: id, onTurn: saveTurn });

  const send = useCallback(
    async (question: string) => {
      const mine: Message = { id: crypto.randomUUID(), role: "user", content: question, sources: [] };
      setMessages((m) => [...(m ?? []), mine]);
      setDraft({ content: "", pulse: 0 });
      stick.current = true;
      abort.current = new AbortController();
      let failed = "";
      try {
        await ask(
          id,
          question,
          (e) => {
            if (e.type === "delta") setDraft((d) => d && { content: d.content + e.text, pulse: d.pulse + 1 });
            else if (e.type === "error") failed = e.detail;
            else {
              setDraft(null);
              setMessages((m) => [...(m ?? []), e.message]);
              setChat((c) => c && { ...c, title: e.title });
              touchChat({ id, title: e.title });
            }
          },
          abort.current.signal,
        );
      } catch (e) {
        if (e instanceof DOMException && e.name === "AbortError") failed = "Interrompido.";
        else failed = e instanceof ApiError ? e.message : "A ligação ao servidor falhou.";
      }
      abort.current = null;
      // failed or stopped mid-answer: what arrived stays on screen, with the reason
      if (failed) setDraft((d) => ({ content: d?.content ?? "", pulse: 0, error: failed }));
    },
    [id, touchChat],
  );

  // load the conversation; a question from the start page is asked right away
  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const [c, m] = await Promise.all([api<Chat>(`/chats/${id}`), api<Message[]>(`/chats/${id}/messages`)]);
        if (cancelled) return;
        setChat(c);
        setMessages(m);
        const pending = sessionStorage.getItem(PENDING + id);
        if (pending) {
          sessionStorage.removeItem(PENDING + id);
          void send(pending);
        }
      } catch (e) {
        if (!cancelled && e instanceof ApiError && e.status === 404) router.replace("/");
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [id, router, send]);

  useEffect(() => {
    if (stick.current) bottom.current?.scrollIntoView({ block: "end" });
  }, [messages, draft]);

  useEffect(() => () => abort.current?.abort(), []);

  const answering = draft !== null && !draft.error;

  return (
    <div className="flex h-full flex-col">
      <header className="flex h-12 shrink-0 items-center gap-2 px-3">
        <SidebarTrigger className="md:hidden" />
        <h1 className="truncate text-sm font-medium text-foreground/90">{chat?.title ?? ""}</h1>
      </header>

      <div
        className="flex-1 overflow-y-auto px-4"
        onScroll={(e) => {
          const el = e.currentTarget;
          stick.current = el.scrollHeight - el.scrollTop - el.clientHeight < 80;
        }}
      >
        <div className="mx-auto max-w-3xl space-y-6 pt-4 pb-10">
          {messages === null && (
            <div className="flex justify-center pt-24">
              <Ring size={120} state="thinking" />
            </div>
          )}
          {messages?.map((m) =>
            m.role === "user" ? (
              <UserMessage key={m.id} content={m.content} voice={m.voice} />
            ) : (
              <Answer key={m.id} content={m.content} sources={m.sources} voice={m.voice} />
            ),
          )}
          {draft && (
            <div className="flex gap-3">
              <Ring
                size={44}
                state={draft.error ? "idle" : draft.content ? "speaking" : "thinking"}
                pulse={draft.pulse}
                className="-mt-1.5 -ml-2 shrink-0"
              />
              <div className="min-w-0 flex-1">
                {draft.content ? (
                  <Markdown content={draft.content} />
                ) : (
                  !draft.error && <p className="pt-1.5 text-sm text-muted-foreground">A pensar...</p>
                )}
                {draft.error && <p className="mt-2 text-sm text-destructive">{draft.error}</p>}
              </div>
            </div>
          )}
          <div ref={bottom} />
        </div>
      </div>

      <div className="shrink-0 px-4 pb-4">
        <div className="mx-auto max-w-3xl">
          {voice.status !== "off" && (
            <div className="mb-3 flex items-center gap-3 rounded-2xl border border-brand/20 bg-brand/5 px-3 py-2">
              <Ring size={64} live={voice.presence} className="-my-2 shrink-0" />
              <div className="min-w-0 flex-1 [&_div]:text-left [&_p]:text-left">
                <VoiceCaptions voice={voice} />
              </div>
            </div>
          )}
          {voice.error && <p className="mb-2 text-center text-sm text-destructive">{voice.error}</p>}
          <Composer
            voice={voice}
            onSend={send}
            busy={answering || messages === null}
            onStop={() => abort.current?.abort()}
            placeholder="Responder ao Jarvis..."
          />
          <p className="mt-2 text-center text-xs text-muted-foreground">
            O Jarvis pode enganar-se. Confirma o que for importante.
          </p>
        </div>
      </div>
    </div>
  );
}

/** "said, not written" */
function VoiceMark() {
  return (
    <span title="Dito por voz" className="flex items-center gap-1 text-xs text-muted-foreground">
      <Mic className="size-3" />
      por voz
    </span>
  );
}

function UserMessage({ content, voice }: { content: string; voice?: boolean }) {
  return (
    <div className="flex items-end justify-end gap-2">
      {voice && <VoiceMark />}
      <div className="max-w-[85%] rounded-2xl bg-secondary px-4 py-2.5 text-[15px] leading-relaxed whitespace-pre-wrap">
        {content}
      </div>
    </div>
  );
}

function Answer({ content, sources, voice }: { content: string; sources: Source[]; voice?: boolean }) {
  return (
    <div className="text-[15px]">
      {voice && (
        <div className="mb-1">
          <VoiceMark />
        </div>
      )}
      <Markdown content={content} />
      {sources.length > 0 && (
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
      )}
    </div>
  );
}
