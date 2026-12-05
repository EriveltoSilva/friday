"use client";

/**
 * A voice conversation with the assistant (Gemini Live, lib/voice/live.ts),
 * for a page: the microphone button toggles it, the ring follows it.
 *
 *   const voice = useVoice();
 *   <Ring live={voice.presence} />       the ring hears and speaks with the real voice
 *   <Composer voice={voice} />           the microphone button
 *
 * `presence` is a ref (it changes ~30x a second, for the ring's canvas);
 * `state` and `captions` are React state, for the rest of the page.
 *
 * Options: `chatId` gives the assistant that conversation as context (the
 * backend puts it in the token); `onTurn` gets every finished turn, to save
 * it in the history. The turns are handed over one at a time, in order.
 * The tools the voice model asks for (other than ending the conversation)
 * run in the backend: POST /voice/tools.
 */

import { useCallback, useEffect, useRef, useState } from "react";

import { post } from "@/lib/api";
import type { Presence, PresenceState } from "@/lib/ring/voice";
import { LiveVoice, type LiveStatus } from "@/lib/voice/live";

export interface Voice {
  status: LiveStatus;
  state: PresenceState | null; // null = no conversation
  captions: { user: string; assistant: string };
  error: string;
  presence: React.RefObject<Presence | null>;
  toggle: () => void;
  /** Resolves once every turn so far has been handed to onTurn (and saved). */
  saving: () => Promise<void>;
}

/** Gemini's reasons, in words for the user. */
function explain(reason: string): string {
  if (/quota|exhausted|429/i.test(reason)) return "A voz está sem quota no Gemini neste momento.";
  if (/permission|notallowed|denied/i.test(reason)) return "O browser não deu acesso ao microfone.";
  if (/notfound|device/i.test(reason)) return "Não encontrei nenhum microfone.";
  if (/inatividade/.test(reason)) return "Conversa de voz terminada por inatividade.";
  return reason;
}

interface Options {
  chatId?: string;
  onTurn?: (user: string, assistant: string) => Promise<void>;
}

export function useVoice({ chatId, onTurn }: Options = {}): Voice {
  const [status, setStatus] = useState<LiveStatus>("off");
  const [state, setState] = useState<PresenceState | null>(null);
  const [captions, setCaptions] = useState({ user: "", assistant: "" });
  const [error, setError] = useState("");
  const presence = useRef<Presence | null>(null);
  const live = useRef<LiveVoice | null>(null);
  const options = useRef<Options>({});
  const queue = useRef<Promise<void>>(Promise.resolve());

  useEffect(() => {
    options.current = { chatId, onTurn };
  }, [chatId, onTurn]);

  useEffect(() => {
    const v = new LiveVoice({
      getToken: () =>
        post<{ token: string; model: string }>("/voice/web-token", { chat_id: options.current.chatId ?? null }),
      // search_history, remember...: run by the backend, checked and recorded like the text's
      onTool: async (name, args) =>
        (await post<{ result: unknown }>("/voice/tools", { name, args, chat_id: options.current.chatId ?? null }))
          .result,
      onTurn: (user, assistant) => {
        queue.current = queue.current.then(async () => {
          try {
            await options.current.onTurn?.(user, assistant);
          } catch {
            setError("Não consegui guardar a conversa de voz no histórico.");
          }
        });
      },
      onPresence: (p) => {
        presence.current = p;
        setState(p?.state ?? null); // React skips the render when it didn't change
      },
      onCaption: (who, text) => setCaptions((c) => ({ ...c, [who]: text })),
      onStatus: (s, detail) => {
        setStatus(s);
        if (s === "connecting") {
          setError("");
          setCaptions({ user: "", assistant: "" });
        }
        if (s === "off" && detail) setError(explain(detail));
      },
    });
    live.current = v;
    return () => v.stop();
  }, []);

  const toggle = useCallback(() => {
    const v = live.current;
    if (!v) return;
    if (v.status === "off") void v.start();
    else v.stop();
  }, []);

  const saving = useCallback(() => queue.current, []);

  return { status, state, captions, error, presence, toggle, saving };
}
