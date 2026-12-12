"use client";

/**
 * A conversation: its messages, the answer streaming in, and the composer.
 *
 * While the assistant answers, the ring beside the answer thinks (nothing
 * yet) and then speaks (a pulse for every piece of text that arrives).
 * The tools it uses show as chips; one that can't be undone waits for the
 * user's yes or no in a card (also after a reload: the chat says so).
 * Stop asks the backend to stop (what was written is kept); the last answer
 * can be copied, read out loud or answered again.
 * A voice conversation here knows the conversation so far, and every turn
 * of it is saved and shows up in the list, marked with a microphone; the
 * tools the voice asks for run in the backend, like the text's.
 * A web page the agent writes is an artifact: a card under that answer, and it opens in
 * a panel at the right (artifact-panel.tsx), on its own when an answer makes a new one.
 */

import { PanelRight } from "lucide-react";
import Link from "next/link";
import { useParams, useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";

import { AgentsPanel } from "@/components/agents-panel";
import { Answer, ConfirmCard, ProgressCard, VoiceMark } from "@/components/answer";
import { ArtifactCard, ArtifactPanel, isPage, pagesWritten, type WorkFile } from "@/components/artifact-panel";
import { ChatFiles } from "@/components/chat-files";
import { BriefCard } from "@/components/brief-card";
import { PagePreview } from "@/components/page-preview";
import { useApp } from "@/components/app-shell";
import { Composer } from "@/components/composer";
import { Markdown } from "@/components/markdown";
import { Ring } from "@/components/ring";
import { SkillProposalCard } from "@/components/skill-proposal";
import { SidebarTrigger } from "@/components/ui/sidebar";
import { VoiceCaptions } from "@/components/voice-captions";
import { VoiceConfirmCard } from "@/components/voice-confirm";
import { VoiceFailureCard } from "@/components/voice-failure";
import { rememberError } from "@/lib/common/errors.ts";
import type { ClassicEvent } from "@/lib/common/voice/classic.ts";
import { useVoice } from "@/hooks/use-voice";
import {
  type Agent,
  type AnswerEvent,
  ApiError,
  api,
  type Chat,
  type Message,
  PENDING,
  type Pending,
  patch,
  post,
  type SkillProposal,
  streamAnswer,
  type ShownFile,
  shownUrl,
  type ToolUse,
  type VoiceSaved,
} from "@/lib/api";

interface Draft {
  content: string;
  pulse: number; // pieces received so far
  tools: ToolUse[];
  error?: string;
  notice?: string; // the model changed mid-answer (quota, credit, down...)
}

const EMPTY: Draft = { content: "", pulse: 0, tools: [] };

export function ChatRoom() {
  const { id } = useParams<{ id: string }>();
  const router = useRouter();
  const { touchChat, models, setModel, projects } = useApp();
  const [chat, setChat] = useState<Chat | null>(null);
  const [messages, setMessages] = useState<Message[] | null>(null);
  const [draft, setDraft] = useState<Draft | null>(null);
  const [pending, setPending] = useState<Pick<Pending, "tool_call_id" | "name" | "label"> | null>(null);
  const [streaming, setStreaming] = useState(false);
  const abort = useRef<AbortController | null>(null);
  const bottom = useRef<HTMLDivElement>(null);
  const stick = useRef(true); // follow the answer unless the user scrolled up
  const [proposals, setProposals] = useState<SkillProposal[]>([]);
  const [files, setFiles] = useState<{ chat: string; list: WorkFile[] }>({ chat: id, list: [] });
  // the page open at the right, in this conversation (another one starts with it closed)
  const [shown, setShown] = useState<{ chat: string; path: string | null; open: boolean }>({ chat: id, path: null, open: false });
  const artifact = shown.chat === id ? shown : { chat: id, path: null, open: false };
  const knownPages = useRef<{ chat: string; pages: Set<string> } | null>(null); // to notice a new page
  const openArtifact = useCallback((path: string) => setShown({ chat: id, path, open: true }), [id]);
  const closeArtifact = useCallback(() => setShown((a) => ({ ...a, open: false })), []);

  // procedures the agent learned here, waiting for the user's yes (learned in the
  // background after the next message, or after a few quiet minutes)
  const loadProposals = useCallback(
    () => api<SkillProposal[]>(`/skills/proposals?chat_id=${id}`).then(setProposals, () => {}),
    [id],
  );
  useEffect(() => {
    void loadProposals();
    const timer = window.setInterval(() => void loadProposals(), 60_000);
    return () => window.clearInterval(timer);
  }, [loadProposals]);

  const askRef = useRef<(text: string, onEvent: (e: ClassicEvent) => void) => Promise<void>>(async () => {});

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
  // the call ended: the BAIO learns from it what is worth remembering (in the backend)
  const endCall = useCallback(
    (started_at: string) => void post(`/chats/${id}/voice/end`, { started_at }).catch(() => {}),
    [id],
  );
  // open_file: a file of mine from any conversation, project or agent, shown here
  const [opened, setOpened] = useState<ShownFile | null>(null);
  const [briefShown, setBriefShown] = useState<"day" | "evening" | null>(null); // daily_brief by voice
  const closeBrief = useCallback(() => setBriefShown(null), []);
  const voice = useVoice({
    chatId: id,
    onTurn: saveTurn,
    onEnd: endCall,
    ask: (text, onEvent) => askRef.current(text, onEvent),
    onShow: setOpened,
    onBrief: setBriefShown,
  });

  // a procedure learned during a call: the voice mentions it at a calm moment
  const told = useRef(new Set<string>());
  const { note, status: voiceStatus } = voice;
  useEffect(() => {
    for (const p of proposals) {
      if (told.current.has(p.id)) continue;
      told.current.add(p.id); // those from before the call are only marked as known
      if (voiceStatus === "on")
        note(`Aprendeste um procedimento, «${p.name}», que está no ecrã à espera da validação do utilizador: diz-lho numa frase.`);
    }
  }, [proposals, note, voiceStatus]);

  // the classic voice hears the answer too, to say it as it arrives
  const listen = useRef<((e: AnswerEvent) => void) | null>(null);

  /** Stream an answer endpoint into the draft; the saved message replaces it at the end. */
  const run = useCallback(
    async (path: string, body: unknown, start: Draft) => {
      setDraft(start);
      setPending(null);
      setStreaming(true);
      stick.current = true;
      abort.current = new AbortController();
      let failed = "";
      let done = false;
      const onEvent = (e: AnswerEvent) => {
        listen.current?.(e);
        if (e.type === "delta")
          setDraft((d) => d && { ...d, content: d.content + e.text, pulse: d.pulse + 1 });
        else if (e.type === "tool") {
          if (e.show) setOpened(e.show);
          setDraft((d) => d && { ...d, tools: [...d.tools, { name: e.name, status: e.status, label: e.label }] });
        }
        else if (e.type === "confirm")
          setPending({ tool_call_id: e.call.id, name: e.call.name, label: e.call.label });
        else if (e.type === "switch") setDraft((d) => d && { ...d, notice: e.detail });
        else if (e.type === "error") failed = e.code ? `${e.detail} (${e.code})` : e.detail;
        else {
          done = true;
          setDraft(null);
          setMessages((m) => [...(m ?? []), e.message]);
          setChat((c) => c && { ...c, title: e.title });
          touchChat({ id, title: e.title });
          for (const ms of [4000, 12000]) window.setTimeout(() => void loadProposals(), ms);
        }
      };
      try {
        await streamAnswer(path, body, onEvent, abort.current.signal);
      } catch (e) {
        if (e instanceof DOMException && e.name === "AbortError") failed = "Interrompido.";
        else failed = e instanceof ApiError ? e.message : "A ligação ao servidor falhou.";
      }
      abort.current = null;
      setStreaming(false);
      if (failed) rememberError(failed, "conversa");
      // failed or stopped before anything was saved: what arrived stays, with the reason
      if (failed && !done) setDraft((d) => ({ ...(d ?? EMPTY), pulse: 0, error: failed }));
      else if (failed) setDraft({ ...EMPTY, error: failed });
    },
    [id, touchChat, loadProposals],
  );

  const waiting = useRef(false); // a tool waits for a yes (mirrors `pending`, for send)
  useEffect(() => {
    waiting.current = pending !== null;
  }, [pending]);

  const send = useCallback(
    async (question: string) => {
      const dropped = waiting.current; // the backend closes that answer, saying it wasn't done
      const mine: Message = { id: crypto.randomUUID(), role: "user", content: question, sources: [] };
      setMessages((m) => [...(m ?? []), mine]);
      await run(`/chats/${id}/messages`, { content: question }, EMPTY);
      if (dropped) setMessages(await api<Message[]>(`/chats/${id}/messages`));
    },
    [id, run],
  );

  // the classic voice asks like the composer does; what the answer says comes back to it
  useEffect(() => {
    askRef.current = async (text, onEvent) => {
      listen.current = (e) => {
        if (e.type === "delta") onEvent({ type: "delta", text: e.text });
        else if (e.type === "confirm") onEvent({ type: "confirm", label: e.call.label });
        else if (e.type === "error") onEvent({ type: "error", detail: e.detail });
      };
      try {
        await send(text);
      } finally {
        listen.current = null;
      }
    };
  }, [send]);

  // a background agent ended or stopped to ask: the backend posts the news in this
  // conversation at its next calm moment; load it, and the voice says it
  const streamingRef = useRef(false);
  useEffect(() => {
    streamingRef.current = streaming;
  }, [streaming]);
  const onAgent = useCallback(
    (a: Agent) => {
      if (voiceStatus === "on" && (a.status === "done" || a.status === "waiting" || a.status === "failed"))
        note(
          a.status === "waiting"
            ? `O agente «${a.title}» precisa do sim do utilizador para: ${a.pending?.label ?? "uma ação"}. Diz-lho numa frase.`
            : `O agente «${a.title}» ${a.status === "done" ? "acabou" : "falhou"}: diz-lho numa frase; o relatório está no ecrã.`,
        );
      window.setTimeout(() => {
        if (!streamingRef.current) void api<Message[]>(`/chats/${id}/messages`).then(setMessages, () => {});
      }, 3_000);
    },
    [id, note, voiceStatus],
  );

  /** 👍/👎 on an answer: shown at once, put back if the server says no. */
  const rate = useCallback(
    (messageId: string, rating: number) => {
      const set = (r: number | null) =>
        setMessages((all) => all?.map((x) => (x.id === messageId ? { ...x, rating: r } : x)) ?? all);
      const before = messages?.find((x) => x.id === messageId)?.rating ?? null;
      set(rating || null);
      api<Message>(`/chats/${id}/messages/${messageId}/rating`, {
        method: "POST",
        body: JSON.stringify({ rating }),
      }).catch(() => set(before));
    },
    [id, messages],
  );

  const retry = useCallback(() => {
    // the last answer goes away; the new one takes its place
    setMessages((m) => (m && m.at(-1)?.role === "assistant" ? m.slice(0, -1) : m));
    return run(`/chats/${id}/retry`, {}, EMPTY);
  }, [id, run]);

  const confirm = useCallback(
    (approve: boolean) => {
      if (!pending) return;
      const url = `/chats/${id}/tool-calls/${pending.tool_call_id}/confirm`;
      return run(url, { approve }, { ...(draft ?? EMPTY), error: undefined });
    },
    [id, pending, draft, run],
  );

  /** Ask the backend to stop: the answer then ends by itself, with what was written. */
  const stop = useCallback(async () => {
    try {
      await post(`/chats/${id}/cancel`, {});
    } catch {
      abort.current?.abort();
    }
  }, [id]);

  async function chooseModel(model: string) {
    const isDefault = models.find((m) => m.id === model)?.default;
    const saved = await patch<Chat>(`/chats/${id}`, { model: isDefault ? null : model });
    setChat((c) => c && { ...c, model: saved.model });
    setModel(model);
  }

  // load the conversation; a question from the start page is asked right away
  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const [c, m] = await Promise.all([api<Chat>(`/chats/${id}`), api<Message[]>(`/chats/${id}/messages`)]);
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
        if (!cancelled && e instanceof ApiError && e.status === 404) router.replace("/");
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [id, router, send]);

  useEffect(() => {
    if (stick.current) bottom.current?.scrollIntoView({ block: "end" });
  }, [messages, draft, pending]);

  useEffect(() => () => abort.current?.abort(), []);

  // the conversation's files: again after each answer, and as soon as one writes a file;
  // a page that wasn't there before opens at the right
  const written = draft?.tools.filter((t) => t.name === "write_file" && t.status === "done").length ?? 0;
  const filesVersion = (messages?.length ?? 0) * 1000 + written;
  useEffect(() => {
    api<WorkFile[]>(`/chats/${id}/files`).then(
      (found) => {
        setFiles({ chat: id, list: found });
        const pages = found.filter((f) => isPage(f.path)).map((f) => f.path);
        const before = knownPages.current?.chat === id ? knownPages.current.pages : null;
        knownPages.current = { chat: id, pages: new Set(pages) };
        const fresh = before ? pages.filter((p) => !before.has(p)) : [];
        if (fresh.length) setShown({ chat: id, path: fresh.at(-1) ?? null, open: true });
      },
      () => setFiles({ chat: id, list: [] }),
    );
  }, [id, filesVersion]);
  const chatFiles = files.chat === id ? files.list : [];
  const pages = chatFiles.filter((f) => isPage(f.path));

  const project = projects.find((p) => p.id === chat?.project_id);
  const lastAnswer = messages?.findLast((m) => m.role === "assistant");
  const canRetry = !streaming && !pending && messages?.at(-1) !== undefined;

  return (
    <div className="flex h-full">
    <div className="flex h-full min-w-0 flex-1 flex-col">
      <header className="flex h-12 shrink-0 items-center gap-2 px-3">
        <SidebarTrigger className="md:hidden" />
        {project && (
          <>
            <Link href={`/projeto/${project.id}`} className="truncate text-sm text-muted-foreground hover:text-foreground">
              {project.name}
            </Link>
            <span className="text-sm text-muted-foreground">/</span>
          </>
        )}
        <h1 className="truncate text-sm font-medium text-foreground/90">{chat?.title ?? ""}</h1>
        {pages.length > 0 && (
          <button
            onClick={() => setShown({ chat: id, path: artifact.path ?? pages.at(-1)?.path ?? null, open: !artifact.open })}
            title={artifact.open ? "Fechar a página" : "Abrir a página"}
            aria-pressed={artifact.open}
            className="ml-auto rounded-md p-1.5 text-muted-foreground hover:bg-accent hover:text-foreground"
          >
            <PanelRight className="size-4" />
          </button>
        )}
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
              <div key={m.id}>
                <Answer
                  content={m.content}
                  sources={m.sources}
                  tools={m.tool_calls}
                  voice={m.voice}
                  onRetry={canRetry && !draft && m === lastAnswer && m === messages.at(-1) && !m.voice ? retry : undefined}
                  rating={m.rating}
                  onRate={(rating) => rate(m.id, rating)}
                />
                {pagesWritten(m.tool_calls, chatFiles).map((path) => (
                  <div key={path} className="pl-11">
                    <ArtifactCard path={path} active={artifact.open && artifact.path === path} onOpen={() => openArtifact(path)} />
                  </div>
                ))}
                {proposals
                  .filter((p) => p.message_id === m.id)
                  .map((p) => (
                    <div key={p.id} className="pl-11">
                      <SkillProposalCard
                        proposal={p}
                        onDone={() => setProposals((all) => all.filter((x) => x.id !== p.id))}
                      />
                    </div>
                  ))}
              </div>
            ),
          )}
          {proposals
            .filter((p) => !messages?.some((m) => m.id === p.message_id))
            .map((p) => (
              <SkillProposalCard
                key={p.id}
                proposal={p}
                onDone={() => setProposals((all) => all.filter((x) => x.id !== p.id))}
              />
            ))}
          {draft && (
            <div className="flex gap-3">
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
                {pending && <ConfirmCard pending={pending} busy={streaming} onAnswer={confirm} />}
                {draft.error && (
                  <div className="mt-2 flex items-center gap-3">
                    <p className="text-sm text-destructive">{draft.error}</p>
                    {canRetry && (
                      <button onClick={retry} className="text-sm text-muted-foreground underline hover:text-foreground">
                        Tentar outra vez
                      </button>
                    )}
                  </div>
                )}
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
          <ChatFiles chatId={id} files={chatFiles} onOpen={openArtifact} />
          <AgentsPanel chatId={id} version={messages?.length ?? 0} onChange={onAgent} />
          <VoiceConfirmCard voice={voice} />
          <VoiceFailureCard voice={voice} onText={() => document.querySelector("textarea")?.focus()} />
          <Composer
            voice={voice}
            onSend={(q) => void send(q)}
            busy={streaming || messages === null}
            onStop={() => void stop()}
            placeholder={pending ? "Responde primeiro ao pedido de confirmação..." : "Responder ao Jarvis..."}
            model={chat ? (chat.model ?? models.find((m) => m.default)?.id) : undefined}
            onModel={(m) => void chooseModel(m)}
          />
          <p className="mt-2 text-center text-xs text-muted-foreground">
            O Jarvis pode enganar-se. Confirma o que for importante.
          </p>
        </div>
      </div>
    </div>
    <ArtifactPanel chatId={id} path={artifact.path} open={artifact.open} version={filesVersion} onClose={closeArtifact} />
    {briefShown && <BriefCard kind={briefShown} onClose={closeBrief} />}
    {opened && (
      <PagePreview path={shownUrl(opened)} name={opened.name} plain={!opened.page} onClose={() => setOpened(null)} />
    )}
    </div>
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
