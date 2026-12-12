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
 * run in the backend: POST /voice/tools. An action that needs the user's yes waits
 * (`pending`): the user answers aloud ("eu aprovo", "eu nego": what this page HEARD
 * goes with confirm_action, never what the model says) or on the card (`answer`).
 * When the conversation fails, `failure`
 * says why (key, quota, network, dropped, mic) for <VoiceFailureCard>.
 */

import { useCallback, useEffect, useRef, useState } from "react";

import { ApiError, api, post, postForBytes, type ShownFile, type UserSettings } from "@/lib/api";
import type { Presence, PresenceState } from "@/lib/ring/voice";
import { connectGemini, LiveVoice, type LiveStatus, type VoiceFailure } from "@/lib/voice/live";
import { rememberError } from "@/lib/common/errors.ts";
import { ClassicVoice, type ClassicEvent } from "@/lib/common/voice/classic.ts";

export type VoiceMode = "live" | "classic";

export interface Voice {
  status: LiveStatus;
  state: PresenceState | null; // null = no conversation
  captions: { user: string; assistant: string };
  error: string;
  /** Why the last conversation failed (null: it didn't), for the way-out card. */
  failure: VoiceFailure | null;
  dismiss: () => void;
  /** The engine of the conversation (the last one, when off): Gemini Live or the classic voice. */
  mode: VoiceMode;
  /** Tell the user something at the next calm moment of the conversation. */
  note: (text: string) => void;
  presence: React.RefObject<Presence | null>;
  toggle: () => void;
  /** Resolves once every turn so far has been handed to onTurn (and saved). */
  saving: () => Promise<void>;
  /** An action waiting for the user's yes (Aprovo / Nego), or null. */
  pending: PendingAction | null;
  answer: (approve: boolean) => Promise<void>;
}

/** A new notification, outside the quiet hours (notifications-menu.tsx sends it). */
export const NOTICE_EVENT = "baio:notice";

export interface PendingAction {
  id: string;
  what: string;
}

type ToolResult = { needs_confirmation?: boolean; confirm_id?: string; what?: string; error?: string; show?: ShownFile; show_brief?: "day" | "evening" };

interface Options {
  chatId?: string;
  onTurn?: (user: string, assistant: string) => Promise<void>;
  /** The call ended and every turn was saved: `startedAt` is when it began (for the memory pass). */
  onEnd?: (startedAt: string) => void;
  /** open_file: a file of mine on the server to show on the page. */
  onShow?: (file: ShownFile) => void;
  /** daily_brief by voice: the brief's card is shown while it is told. */
  onBrief?: (kind: "day" | "evening") => void;
  /** The classic voice asks the text agent through this (the page shows the answer as typed). */
  ask?: (text: string, onEvent: (e: ClassicEvent) => void) => Promise<void>;
}

export function useVoice({ chatId, onTurn, onEnd, ask, onShow, onBrief }: Options = {}): Voice {
  const [status, setStatus] = useState<LiveStatus>("off");
  const [state, setState] = useState<PresenceState | null>(null);
  const [captions, setCaptions] = useState({ user: "", assistant: "" });
  const [error, setError] = useState("");
  const [failure, setFailure] = useState<VoiceFailure | null>(null);
  const presence = useRef<Presence | null>(null);
  const live = useRef<LiveVoice | null>(null);
  const classic = useRef<ClassicVoice | null>(null);
  const engine = useRef<LiveVoice | ClassicVoice | null>(null); // the one in use
  const [mode, setMode] = useState<VoiceMode>("live");
  const options = useRef<Options>({});
  const queue = useRef<Promise<void>>(Promise.resolve());
  const startedAt = useRef<string | null>(null); // the call in progress began then
  const heard = useRef(""); // what the user said last (our transcription, for confirmations)
  const [pending, setPending] = useState<PendingAction | null>(null);

  useEffect(() => {
    options.current = { chatId, onTurn, onEnd, ask, onShow, onBrief };
  }, [chatId, onTurn, onEnd, ask, onShow, onBrief]);

  useEffect(() => {
    const shown = {
      onPresence: (p: Presence | null) => {
        presence.current = p;
        setState(p?.state ?? null); // React skips the render when it didn't change
      },
      onCaption: (who: "user" | "assistant", text: string) => {
        if (who === "user") heard.current = text;
        setCaptions((c) => ({ ...c, [who]: text }));
      },
      onStatus: (s: LiveStatus, detail?: string, failed?: VoiceFailure) => {
        setStatus(s);
        if (s === "connecting") {
          setError("");
          setFailure(null);
          setCaptions({ user: "", assistant: "" });
          startedAt.current = new Date().toISOString();
        }
        if (s === "off" && startedAt.current) {
          const began = startedAt.current;
          startedAt.current = null;
          void queue.current.then(() => options.current.onEnd?.(began));
        }
        if (s === "off") setPending(null); // it expires on the server too
        if (s === "off" && detail) setError(detail);
        if (s === "off" && failed) {
          setFailure(failed);
          rememberError(`${detail ?? ""} (${failed})`, "voz");
        }
      },
    };
    const v = new LiveVoice({
      ...shown,
      getToken: () =>
        post<{ token: string; model: string; slow: string[] }>("/voice/web-token", {
          chat_id: options.current.chatId ?? null,
        }),
      connect: connectGemini,
      // search_history, remember...: run by the backend, checked and recorded like the text's
      onTool: async (name, args, signal) => {
        const said = name === "confirm_action" ? heard.current : "";
        const body = JSON.stringify({ name, args, chat_id: options.current.chatId ?? null, heard: said });
        const result = (await api<{ result: ToolResult }>("/voice/tools", { method: "POST", body, signal })).result;
        if (result.show) options.current.onShow?.(result.show);
        if (result.show_brief) options.current.onBrief?.(result.show_brief);
        if (result.needs_confirmation && result.confirm_id) setPending({ id: result.confirm_id, what: result.what ?? "" });
        else if (name === "confirm_action" && !result.error?.includes("pergunta outra vez")) setPending(null);
        return result;
      },
      onTurn: (user, assistant) => {
        queue.current = queue.current.then(async () => {
          try {
            await options.current.onTurn?.(user, assistant);
          } catch {
            setError("Não consegui guardar a conversa de voz no histórico.");
          }
        });
      },
    });
    // the classic voice: speech to text and the voice on our server (Whisper, Piper), the
    // answer from the text agent; without Piper there, the browser's own voice
    let serverVoice = true;
    const c = new ClassicVoice({
      ...shown,
      transcribe: async (wav, signal) =>
        (await api<{ text: string }>("/voice/transcribe", { method: "POST", body: wav, signal, headers: { "Content-Type": "audio/wav" } })).text,
      speak: async (text, signal) => {
        if (!serverVoice) return null;
        try {
          return await postForBytes("/voice/speak", { text }, signal);
        } catch (e) {
          if (e instanceof ApiError && e.status === 501) serverVoice = false;
          return null;
        }
      },
      ask: (text, onEvent) => options.current.ask?.(text, onEvent) ?? Promise.resolve(),
    });
    live.current = v;
    classic.current = c;
    return () => {
      v.stop();
      c.stop();
    };
  }, []);

  const toggle = useCallback(() => {
    const running = engine.current;
    if (running && running.status !== "off") return running.stop();
    void (async () => {
      // the user's choice (Definições, or the card after Live failed); auto starts with Live
      const settings = await api<UserSettings>("/me/settings").catch(() => null);
      const useClassic = settings?.voice_mode === "classic" && !!options.current.ask;
      const next = useClassic ? classic.current : live.current;
      if (!next || next.status !== "off") return;
      engine.current = next;
      setMode(useClassic ? "classic" : "live");
      await next.start();
    })();
  }, []);

  const saving = useCallback(() => queue.current, []);
  const dismiss = useCallback(() => {
    setFailure(null);
    setError("");
  }, []);
  const note = useCallback((text: string) => engine.current?.note(text), []);

  // the day's alerts (a reminder, an agent done, a meeting soon) told at a calm moment
  useEffect(() => {
    if (status !== "on") return;
    const tell = (e: Event) => {
      const n = (e as CustomEvent<{ title: string; body: string }>).detail;
      engine.current?.note(`Aviso para o utilizador, diz-lho numa frase: ${n.title}. ${n.body}`.trim());
    };
    window.addEventListener(NOTICE_EVENT, tell);
    return () => window.removeEventListener(NOTICE_EVENT, tell);
  }, [status]);

  // Aprovo / Nego on the card: the click is the answer; the model hears how it went
  const answer = useCallback(
    async (approve: boolean) => {
      if (!pending) return;
      setPending(null);
      const body = { approve, chat_id: options.current.chatId ?? null };
      const said = approve ? "Aprovo" : "Nego";
      try {
        const { result } = await post<{ result: unknown }>(`/voice/confirm/${pending.id}`, body);
        engine.current?.note(
          `O utilizador carregou em «${said}» no ecrã para «${pending.what}». Resultado: ${JSON.stringify(result).slice(0, 800)}`,
        );
      } catch {
        setError("Não consegui entregar a tua resposta.");
      }
    },
    [pending],
  );
  return { status, state, captions, error, failure, dismiss, mode, note, presence, toggle, saving, pending, answer };
}
