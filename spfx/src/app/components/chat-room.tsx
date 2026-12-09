/**
 * A conversation: its messages, the answer streaming in, and the composer.
 *
 * While the assistant answers, the ring beside the answer thinks (nothing yet) and then speaks
 * (a pulse for every piece of text). The tools it uses show as chips; one that can't be undone
 * waits for the user's yes or no in a card (also after a reload: the chat says so). Stop ends
 * the answer (what was written is kept); the last answer can be copied, read out loud or
 * answered again.
 *
 * A voice conversation here asks like the composer does (the same messages, marked as spoken)
 * and hears the answer as it arrives; a confirmation is answered aloud or on the card.
 */

import { useCallback, useEffect, useRef, useState } from "react";

import { type AnswerEvent, type Chat, type Message, PENDING, type Pending, type ToolUse } from "../../api/types";
import { AppError, messageOf } from "../../core/errors";
import { useVoice, type VoiceEvent, voiceEvent } from "../hooks/use-voice";
import { navigate } from "../lib/router";
import { Answer, ConfirmCard, ProgressCard, VoiceMark } from "./answer";
import { useApp } from "./app-shell";
import { Composer } from "./composer";
import { Markdown } from "./markdown";
import { Ring } from "./ring";
import { SidebarTrigger } from "./ui/sidebar";
import { VoiceCaptions, VoiceFailureCard } from "./voice";

interface Draft {
  content: string;
  pulse: number; // pieces received so far
  tools: ToolUse[];
  error?: string;
  notice?: string;
}

const EMPTY: Draft = { content: "", pulse: 0, tools: [] };
type Waiting = Pick<Pending, "tool_call_id" | "name" | "label">;

export function ChatRoom({ id }: { id: string }) {
  const { api, touchChat, models, setModel } = useApp();
  const [chat, setChat] = useState<Chat | null>(null);
  const [messages, setMessages] = useState<Message[] | null>(null);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [pending, setPending] = useState<Waiting | null>(null);
  const [streaming, setStreaming] = useState(false);
  const bottom = useRef<HTMLDivElement>(null);
  const stick = useRef(true); // follow the answer unless the user scrolled up
  const listen = useRef<((e: AnswerEvent) => void) | null>(null); // the voice hears the answer too

  const onEvent = useCallback(
    (e: AnswerEvent): string => {
      if (e.type === "delta") setDraft((d) => d && { ...d, content: d.content + e.text, pulse: d.pulse + 1 });
      else if (e.type === "tool") setDraft((d) => d && { ...d, tools: [...d.tools, { name: e.name, status: e.status, label: e.label }] });
      else if (e.type === "confirm") setPending({ tool_call_id: e.call.id, name: e.call.name, label: e.call.label });
      else if (e.type === "switch") setDraft((d) => d && { ...d, notice: e.detail });
      else if (e.type === "error") return e.code ? `${e.detail} (${e.code})` : e.detail;
      else {
        setDraft(null);
        setMessages((m) => [...(m ?? []), e.message]);
        setChat((c) => c && { ...c, title: e.title });
        touchChat({ id, title: e.title });
      }
      return "";
    },
    [id, touchChat],
  );

  /** Read an answer's events into the draft; the saved message replaces it at the end. */
  const run = useCallback(
    async (events: () => AsyncGenerator<AnswerEvent>, start: Draft) => {
      setDraft(start);
      setPending(null);
      setStreaming(true);
      stick.current = true;
      let failed = "";
      let done = false;
      try {
        for await (const e of events()) {
          listen.current?.(e);
          failed = onEvent(e) || failed;
          done = done || e.type === "done";
        }
      } catch (e) {
        failed = messageOf(e);
        listen.current?.({ type: "error", detail: failed });
      }
      setStreaming(false);
      // failed or stopped before anything was saved: what arrived stays, with the reason
      if (failed && !done) setDraft((d) => ({ ...(d ?? EMPTY), pulse: 0, error: failed }));
      else if (failed) setDraft({ ...EMPTY, error: failed });
    },
    [onEvent],
  );

  const waiting = useRef(false); // a tool waits for a yes (mirrors `pending`, for send)
  useEffect(() => {
    waiting.current = pending !== null;
  }, [pending]);

  const send = useCallback(
    async (question: string, voice = false) => {
      const dropped = waiting.current; // that answer is closed, saying it wasn't done
      const mine: Message = { id: `local-${Date.now()}`, role: "user", content: question, sources: [], voice };
      setMessages((m) => [...(m ?? []), mine]);
      await run(() => api.ask(id, question, { voice }), EMPTY);
      if (dropped) setMessages(await api.listMessages(id));
    },
    [api, id, run],
  );

  const rate = useCallback(
    (messageId: string, rating: number) => {
      const set = (r: number | null) => setMessages((all) => all?.map((x) => (x.id === messageId ? { ...x, rating: r } : x)) ?? all);
      const before = messages?.find((x) => x.id === messageId)?.rating ?? null;
      set(rating || null);
      api.rate(id, messageId, rating).catch(() => set(before));
    },
    [api, id, messages],
  );

  const retry = useCallback(() => {
    // the last answer goes away; the new one takes its place
    setMessages((m) => (m && m[m.length - 1]?.role === "assistant" ? m.slice(0, -1) : m));
    return run(() => api.retry(id), EMPTY);
  }, [api, id, run]);

  const confirmCall = useCallback(
    (callId: string, approve: boolean, voice = false) =>
      run(() => api.confirm(id, callId, approve, { voice }), { ...(draft ?? EMPTY), error: undefined }),
    [api, id, draft, run],
  );

  // the voice asks and confirms like the composer and the card; what the answer says comes back to it
  const hear = useCallback(async (go: () => Promise<void>, onEvent: (e: VoiceEvent) => void) => {
    listen.current = (e) => {
      const said = voiceEvent(e);
      if (said) onEvent(said);
    };
    try {
      await go();
    } finally {
      listen.current = null;
    }
  }, []);
  const voice = useVoice({
    ask: useCallback((text, onEvent) => hear(() => send(text, true), onEvent), [hear, send]),
    confirm: useCallback((callId, approve, onEvent) => hear(() => confirmCall(callId, approve, true), onEvent), [hear, confirmCall]),
  });

  const confirm = useCallback(
    (approve: boolean) => {
      if (!pending) return;
      // while the voice waits for this yes, the card answers through it (it says what happened)
      if (voice.status !== "off" && voice.pending?.id === pending.tool_call_id) return voice.answer(approve);
      void confirmCall(pending.tool_call_id, approve);
    },
    [pending, voice, confirmCall],
  );

  async function chooseModel(model: string) {
    const isDefault = models.find((m) => m.id === model)?.default;
    const saved = await api.patchChat(id, { model: isDefault ? null : model });
    setChat((c) => c && { ...c, model: saved.model });
    setModel(model);
  }

  // load the conversation; a question from the start page is asked right away
  useEffect(() => {
    let cancelled = false;
    setChat(null);
    setMessages(null);
    setDraft(null);
    setPending(null);
    void (async () => {
      try {
        const [c, m] = await Promise.all([api.getChat(id), api.listMessages(id)]);
        if (cancelled) return;
        setChat(c);
        setMessages(m);
        if (c.pending) {
          // a tool was waiting for a yes or no when the page was left
          setDraft({ ...EMPTY, content: c.pending.text });
          setPending(c.pending);
        }
        const question = sessionStorage.getItem(PENDING + id);
        if (question) {
          sessionStorage.removeItem(PENDING + id);
          void send(question);
        }
      } catch (e) {
        if (!cancelled && e instanceof AppError && e.status === 404) navigate("/", { replace: true });
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [api, id]); // once per conversation: not again when `send` changes

  useEffect(() => {
    if (stick.current) bottom.current?.scrollIntoView({ block: "end" });
  }, [messages, draft, pending]);

  const lastAnswer = messages ? [...messages].reverse().find((m) => m.role === "assistant") : undefined;
  const canRetry = !streaming && !pending && !!messages?.length;

  return (
    <section className="flex h-full min-w-0 flex-col">
      <header className="flex h-12 shrink-0 items-center gap-2 px-3">
        <SidebarTrigger className="md:hidden" />
        <h1 className="truncate text-sm font-medium text-foreground/90">{chat?.title ?? ""}</h1>
      </header>

      <div
        className="flex-1 overflow-y-auto px-3 md:px-4"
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
              <article key={m.id}>
                <Answer
                  content={m.content}
                  sources={m.sources}
                  tools={m.tool_calls}
                  voice={m.voice}
                  onRetry={canRetry && !draft && m === lastAnswer && m === messages[messages.length - 1] ? retry : undefined}
                  rating={m.rating}
                  onRate={(rating) => rate(m.id, rating)}
                />
              </article>
            ),
          )}
          {draft && <DraftAnswer draft={draft} pending={pending} streaming={streaming} canRetry={canRetry} onConfirm={confirm} onRetry={retry} />}
          <div ref={bottom} />
        </div>
      </div>

      <footer className="shrink-0 px-3 pb-3 md:px-4 md:pb-4">
        <div className="mx-auto max-w-3xl">
          {voice.status !== "off" && (
            <div className="mb-3 flex items-center gap-3 rounded-2xl border border-brand/20 bg-brand/5 px-3 py-2">
              <Ring size={64} live={voice.presence} className="-my-2 shrink-0" />
              <div className="min-w-0 flex-1">
                <VoiceCaptions voice={voice} align="left" />
              </div>
            </div>
          )}
          <VoiceFailureCard voice={voice} />
          <Composer
            voice={voice}
            onSend={(q) => void send(q)}
            busy={streaming || messages === null}
            onStop={() => api.cancel(id)}
            placeholder={pending ? "Responde primeiro ao pedido de confirmação..." : "Responder ao Jarvis..."}
            model={chat ? (chat.model ?? models.find((m) => m.default)?.id) : undefined}
            onModel={(m) => void chooseModel(m)}
          />
          <p className="mt-2 text-center text-xs text-muted-foreground">O Jarvis pode enganar-se. Confirma o que for importante.</p>
        </div>
      </footer>
    </section>
  );
}

function DraftAnswer({
  draft,
  pending,
  streaming,
  canRetry,
  onConfirm,
  onRetry,
}: {
  draft: Draft;
  pending: Waiting | null;
  streaming: boolean;
  canRetry: boolean;
  onConfirm: (approve: boolean) => void;
  onRetry: () => void;
}) {
  return (
    <article className="flex gap-3" aria-live="polite">
      <Ring
        size={44}
        state={draft.error || pending ? "idle" : draft.content ? "speaking" : "thinking"}
        pulse={draft.pulse}
        className="-mt-1.5 -ml-2 shrink-0"
      />
      <div className="min-w-0 flex-1">
        {draft.notice && <p className="mb-1 text-xs text-muted-foreground">{draft.notice}</p>}
        <ProgressCard tools={draft.tools} working={streaming && !pending && !draft.error} />
        {draft.content ? (
          <Markdown content={draft.content} />
        ) : (
          !draft.error && !pending && <p className="pt-1.5 text-sm text-muted-foreground">A pensar...</p>
        )}
        {pending && <ConfirmCard pending={pending} busy={streaming} onAnswer={onConfirm} />}
        {draft.error && (
          <div className="mt-2 flex items-center gap-3">
            <p className="text-sm text-destructive">{draft.error}</p>
            {canRetry && (
              <button onClick={onRetry} className="text-sm text-muted-foreground underline hover:text-foreground">
                Tentar outra vez
              </button>
            )}
          </div>
        )}
      </div>
    </article>
  );
}

function UserMessage({ content, voice }: { content: string; voice?: boolean }) {
  return (
    <div className="flex items-end justify-end gap-2">
      {voice && <VoiceMark />}
      <div className="max-w-[85%] rounded-2xl bg-secondary px-4 py-2.5 text-sm leading-relaxed whitespace-pre-wrap md:text-[15px]">
        {content}
      </div>
    </div>
  );
}
