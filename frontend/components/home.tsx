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
import { useVoice } from "@/hooks/use-voice";
import { type Chat, PENDING, post, type VoiceSaved } from "@/lib/api";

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
  const voice = useVoice({ onTurn: saveTurn });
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
          {(error || voice.error) && (
            <p className="mt-3 text-center text-sm text-destructive">{error || voice.error}</p>
          )}
        </div>
      </div>
    </div>
  );
}
