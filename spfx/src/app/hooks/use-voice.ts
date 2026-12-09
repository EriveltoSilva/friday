/**
 * A voice conversation for a page (lib/voice/browser-voice.ts): the microphone button
 * toggles it, the ring follows it.
 *
 *   const voice = useVoice({ ask, confirm });
 *   <Ring live={voice.presence} />       the ring listens, thinks and speaks with the voice
 *   <Composer voice={voice} />           the microphone button
 *
 * `ask` and `confirm` send a spoken question (and a spoken yes or no) to the text agent, like
 * the composer does, and give the answer's events back (`voiceEvent` converts them).
 * `presence` is a ref (it changes ~30 times a second, for the ring's canvas); the rest is
 * React state. When the conversation fails, `failure` says why.
 */

import { useCallback, useEffect, useRef, useState } from "react";

import type { AnswerEvent } from "../../api/types";
import type { Presence, PresenceState } from "../lib/ring/voice";
import { BrowserVoice, type PendingAction, type VoiceEvent, type VoiceFailure, type VoiceHooks, type VoiceStatus } from "../lib/voice/browser-voice";

export type { PendingAction, VoiceEvent } from "../lib/voice/browser-voice";

export interface Voice {
  status: VoiceStatus;
  state: PresenceState | null; // null: no conversation
  captions: { user: string; assistant: string };
  error: string;
  failure: VoiceFailure | null;
  dismiss: () => void;
  presence: React.RefObject<Presence | null>;
  toggle: () => void;
  /** Stop saying the answer now. */
  skip: () => void;
  /** An action waiting for the user's yes (Aprovo / Nego), or null. */
  pending: PendingAction | null;
  answer: (approve: boolean) => void;
}

interface Options {
  ask: VoiceHooks["ask"];
  confirm: VoiceHooks["confirm"];
}

/** An answer's event as the voice hears it (null: nothing to say). */
export function voiceEvent(e: AnswerEvent): VoiceEvent | null {
  if (e.type === "delta") return { type: "delta", text: e.text };
  if (e.type === "confirm") return { type: "confirm", id: e.call.id, label: e.call.label };
  if (e.type === "error") return { type: "error", detail: e.detail };
  return null;
}

export function useVoice({ ask, confirm }: Options): Voice {
  const [status, setStatus] = useState<VoiceStatus>("off");
  const [state, setState] = useState<PresenceState | null>(null);
  const [captions, setCaptions] = useState({ user: "", assistant: "" });
  const [error, setError] = useState("");
  const [failure, setFailure] = useState<VoiceFailure | null>(null);
  const [pending, setPending] = useState<PendingAction | null>(null);
  const presence = useRef<Presence | null>(null);
  const engine = useRef<BrowserVoice | null>(null);
  const options = useRef<Options>({ ask, confirm });

  useEffect(() => {
    options.current = { ask, confirm };
  }, [ask, confirm]);

  useEffect(() => {
    const v = new BrowserVoice({
      ask: (text, onEvent) => options.current.ask(text, onEvent),
      confirm: (id, approve, onEvent) => options.current.confirm(id, approve, onEvent),
      onPresence: (p) => {
        presence.current = p;
        setState(p?.state ?? null); // React skips the render when it didn't change
      },
      onCaption: (who, text) => setCaptions((c) => ({ ...c, [who]: text })),
      onStatus: (s, detail, failed) => {
        setStatus(s);
        if (s === "connecting") {
          setError("");
          setFailure(null);
          setCaptions({ user: "", assistant: "" });
        }
        if (s === "off" && detail) setError(detail);
        if (s === "off" && failed) setFailure(failed);
      },
      onPending: setPending,
    });
    engine.current = v;
    return () => v.stop();
  }, []);

  const toggle = useCallback(() => {
    const v = engine.current;
    if (!v) return;
    if (v.status === "off") v.start();
    else v.stop();
  }, []);
  const skip = useCallback(() => engine.current?.skip(), []);
  const answer = useCallback((approve: boolean) => void engine.current?.answerPending(approve), []);
  const dismiss = useCallback(() => {
    setError("");
    setFailure(null);
  }, []);

  return { status, state, captions, error, failure, dismiss, presence, toggle, skip, pending, answer };
}
