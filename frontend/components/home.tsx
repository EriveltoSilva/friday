"use client";

/**
 * The start page: the ring, a greeting and the composer.
 *
 * Writing: sending creates the conversation and opens it; the question
 * travels in sessionStorage and the chat page asks it (so the answer
 * streams there). Speaking: the microphone starts a voice conversation
 * right here; the ring hears and speaks, and what is said shows below it.
 * The first turn creates a conversation and every turn is saved in it;
 * when the voice ends, that conversation opens.
 */

import { useRouter } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";

import { useApp } from "@/components/app-shell";
import { Composer } from "@/components/composer";
import { Ring } from "@/components/ring";
import { SidebarTrigger } from "@/components/ui/sidebar";
import { VoiceCaptions } from "@/components/voice-captions";
import { BriefCard } from "@/components/brief-card";
import { PagePreview } from "@/components/page-preview";
import { VoiceConfirmCard } from "@/components/voice-confirm";
import { VoiceFailureCard } from "@/components/voice-failure";
import { rememberError } from "@/lib/common/errors.ts";
import type { ClassicEvent } from "@/lib/common/voice/classic.ts";
import { useVoice } from "@/hooks/use-voice";
import {
  api,
  type Chat,
  patch,
  PENDING,
  post,
  type ShownFile,
  shownUrl,
  type UserSettings,
  streamAnswer,
  type VoiceSaved,
} from "@/lib/api";

function greeting(name: string): string {
  const h = new Date().getHours();
  const hello = h < 5 ? "Boa noite" : h < 12 ? "Bom dia" : h < 20 ? "Boa tarde" : "Boa noite";
  return `${hello}, ${name.split(" ")[0]}`;
}

export function Home() {
  const { session, reloadChats, touchChat, models, model } = useApp();
  // a chat keeps null (the default) unless another model was chosen
  const chosen = models.find((m) => m.id === model && !m.default)?.id ?? null;
  const router = useRouter();
  const spoken = useRef<string | null>(null); // the conversation the voice is saved in

  const saveTurn = useCallback(
    async (user: string, assistant: string) => {
      const first = !spoken.current;
      if (first) spoken.current = (await post<Chat>("/chats", {})).id;
      const id = spoken.current!;
      const saved = await post<VoiceSaved>(`/chats/${id}/voice`, { user, assistant });
      if (first) void reloadChats();
      else touchChat({ id, title: saved.title });
    },
    [reloadChats, touchChat],
  );
  const endCall = useCallback((started_at: string) => {
    if (spoken.current) void post(`/chats/${spoken.current}/voice/end`, { started_at }).catch(() => {});
  }, []);
  // the classic voice: the questions go to the text agent, in a new conversation
  const askByVoice = useCallback(
    async (text: string, onEvent: (e: ClassicEvent) => void) => {
      const first = !spoken.current;
      if (first) spoken.current = (await post<Chat>("/chats", { model: chosen })).id;
      await streamAnswer(`/chats/${spoken.current}/messages`, { content: text }, (e) => {
        if (e.type === "delta") onEvent({ type: "delta", text: e.text });
        else if (e.type === "confirm") onEvent({ type: "confirm", label: e.call.label });
        else if (e.type === "error") onEvent({ type: "error", detail: e.detail });
      });
      if (first) void reloadChats();
    },
    [chosen, reloadChats],
  );
  // open_file: a file of mine from any conversation, project or agent, shown here
  const [opened, setOpened] = useState<ShownFile | null>(null);
  const [briefShown, setBriefShown] = useState<"day" | "evening" | null>(null); // daily_brief by voice
  const closeBrief = useCallback(() => setBriefShown(null), []);
  const voice = useVoice({ onTurn: saveTurn, onEnd: endCall, ask: askByVoice, onShow: setOpened, onBrief: setBriefShown });
  const { status, saving } = voice;

  // the voice ended: open what was said, as a conversation
  useEffect(() => {
    if (status !== "off") return;
    void saving().then(() => {
      if (spoken.current) router.push(`/chat/${spoken.current}`);
    });
  }, [status, saving, router]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const talking = voice.status !== "off";

  async function start(question: string) {
    setBusy(true);
    setError("");
    try {
      const chat = await post<Chat>("/chats", { model: chosen });
      sessionStorage.setItem(PENDING + chat.id, question);
      void reloadChats();
      router.push(`/chat/${chat.id}`);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      rememberError(e instanceof Error ? e.message : String(e), "início");
      setBusy(false);
    }
  }

  return (
    <div className="relative flex h-full flex-col">
      <SidebarTrigger className="absolute top-3 left-3 md:hidden" />
      <div className="flex flex-1 flex-col items-center justify-center px-4 pb-[12vh]">
        <Ring
          size={talking ? 260 : 200}
          state={busy ? "thinking" : "idle"}
          live={voice.presence}
          className="-mb-2 transition-[width,height] duration-500"
        />
        <div className="mb-8 flex min-h-12 w-full max-w-2xl flex-col items-center justify-center">
          {talking ? (
            <VoiceCaptions voice={voice} />
          ) : (
            <h1 className="text-center font-serif text-3xl text-foreground/90 sm:text-4xl">
              {greeting(session.fullName)}
            </h1>
          )}
        </div>
        <div className="w-full max-w-2xl">
          <Composer onSend={start} busy={busy} voice={voice} />
          {!talking && <WelcomeCard />}
          <div className="mt-3">
            <VoiceConfirmCard voice={voice} />
            <VoiceFailureCard voice={voice} onText={() => document.querySelector("textarea")?.focus()} />
          </div>
          {briefShown && <BriefCard kind={briefShown} onClose={closeBrief} />}
          {opened && (
            <PagePreview path={shownUrl(opened)} name={opened.name} plain={!opened.page} onClose={() => setOpened(null)} />
          )}
          {error && (
            <p className="mt-3 text-center text-sm text-destructive">{error}</p>
          )}
        </div>
      </div>
    </div>
  );
}

/** "Conhecer-te": four questions so the BAIO starts remembering the user (until done or skipped). */
function WelcomeCard() {
  const router = useRouter();
  const [show, setShow] = useState(false);

  useEffect(() => {
    api<UserSettings>("/me/settings").then((s) => setShow(!s.intro_done), () => {});
  }, []);

  if (!show) return null;
  return (
    <div className="mt-4 flex items-center gap-3 rounded-xl border border-border px-4 py-3 text-sm">
      <span className="flex-1 text-muted-foreground">
        Ainda não te conheço. Respondes a quatro perguntas rápidas para eu começar a lembrar-me de ti?
      </span>
      <button
        className="text-muted-foreground hover:text-foreground"
        onClick={() => {
          setShow(false);
          void patch("/me/settings", { intro_done: true });
        }}
      >
        Agora não
      </button>
      <button
        className="rounded-md bg-primary px-3 py-1.5 text-primary-foreground"
        onClick={async () => {
          const chat = await post<Chat>("/chats/intro", {});
          router.push(`/chat/${chat.id}`);
        }}
      >
        Começar
      </button>
    </div>
  );
}
