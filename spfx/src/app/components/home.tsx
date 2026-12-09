/**
 * The start page: the ring, a greeting and the composer.
 *
 * Sending creates the conversation and opens it; the question travels in sessionStorage and
 * the chat page asks it (so the answer streams there). Speaking: the microphone starts a voice
 * conversation here (the ring grows and follows it, the captions take the greeting's place);
 * the first question creates the conversation it is saved in, and when the voice ends, that
 * conversation opens.
 */

import { useCallback, useEffect, useRef, useState } from "react";

import { messageOf } from "../../core/errors";
import { PENDING } from "../../api/types";
import type { AnswerEvent } from "../../api/types";
import { useVoice, type VoiceEvent, voiceEvent } from "../hooks/use-voice";
import { navigate } from "../lib/router";
import { useApp } from "./app-shell";
import { Composer } from "./composer";
import { Ring } from "./ring";
import { SidebarTrigger } from "./ui/sidebar";
import { VoiceCaptions, VoiceConfirmCard, VoiceFailureCard } from "./voice";

function greeting(name: string): string {
  const h = new Date().getHours();
  const hello = h < 5 ? "Boa noite" : h < 12 ? "Bom dia" : h < 20 ? "Boa tarde" : "Boa noite";
  return `${hello}, ${name.split(" ")[0]}`;
}

export function Home() {
  const { api, reloadChats, models, model } = useApp();
  // a chat keeps null (the default) unless another model was chosen
  const chosen = models.find((m) => m.id === model && !m.default)?.id ?? null;
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  // the voice: its questions go to the text agent, in a conversation made for it
  const spoken = useRef<string | null>(null);
  const answering = useRef<Promise<void>>(Promise.resolve());
  const listen = useCallback(async (events: AsyncGenerator<AnswerEvent>, onEvent: (e: VoiceEvent) => void) => {
    for await (const e of events) {
      const said = voiceEvent(e);
      if (said) onEvent(said);
    }
  }, []);
  const ask = useCallback(
    async (text: string, onEvent: (e: VoiceEvent) => void) => {
      const first = !spoken.current;
      if (first) spoken.current = (await api.createChat({ model: chosen })).id;
      const id = spoken.current!;
      answering.current = listen(api.ask(id, text, { voice: true }), onEvent);
      if (first) void reloadChats();
      await answering.current;
    },
    [api, chosen, listen, reloadChats],
  );
  const confirm = useCallback(
    async (callId: string, approve: boolean, onEvent: (e: VoiceEvent) => void) => {
      if (!spoken.current) return;
      answering.current = listen(api.confirm(spoken.current, callId, approve, { voice: true }), onEvent);
      await answering.current;
    },
    [api, listen],
  );
  const voice = useVoice({ ask, confirm });
  const talking = voice.status !== "off";

  // the voice ended: open what was said, as a conversation (once its last answer is saved)
  useEffect(() => {
    if (talking || !spoken.current) return;
    const id = spoken.current;
    spoken.current = null;
    void answering.current.catch(() => undefined).then(() => navigate(`/chat/${id}`));
  }, [talking]);

  async function start(question: string) {
    setBusy(true);
    setError("");
    try {
      const chat = await api.createChat({ model: chosen });
      sessionStorage.setItem(PENDING + chat.id, question);
      void reloadChats();
      navigate(`/chat/${chat.id}`);
    } catch (e) {
      setError(messageOf(e));
      setBusy(false);
    }
  }

  return (
    <section className="relative flex h-full flex-col">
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
            <h1 className="text-center font-serif text-2xl text-foreground/90 sm:text-3xl md:text-4xl">
              {greeting(api.user.name)}
            </h1>
          )}
        </div>
        <div className="w-full max-w-2xl">
          <VoiceConfirmCard voice={voice} />
          <VoiceFailureCard voice={voice} />
          <Composer onSend={(q) => void start(q)} busy={busy || talking} voice={voice} />
          {!talking && <WelcomeCard />}
          {error && <p className="mt-3 text-center text-sm text-destructive">{error}</p>}
        </div>
      </div>
    </section>
  );
}

/** "Conhecer-te": four questions so the BAIO starts remembering the user (until done or skipped). */
function WelcomeCard() {
  const { api } = useApp();
  const [show, setShow] = useState(false);

  useEffect(() => {
    api.getSettings().then((s) => setShow(!s.intro_done), () => undefined);
  }, [api]);

  if (!show) return null;
  return (
    <aside className="mt-4 flex flex-col gap-3 rounded-xl border border-border px-4 py-3 text-sm sm:flex-row sm:items-center">
      <span className="flex-1 text-muted-foreground">
        Ainda não te conheço. Respondes a quatro perguntas rápidas para eu começar a lembrar-me de ti?
      </span>
      <div className="flex justify-end gap-3">
        <button
          className="text-muted-foreground hover:text-foreground"
          onClick={() => {
            setShow(false);
            void api.patchSettings({ intro_done: true });
          }}
        >
          Agora não
        </button>
        <button
          className="rounded-md bg-primary px-3 py-1.5 text-primary-foreground"
          onClick={async () => {
            const chat = await api.startIntro();
            navigate(`/chat/${chat.id}`);
          }}
        >
          Começar
        </button>
      </div>
    </aside>
  );
}
