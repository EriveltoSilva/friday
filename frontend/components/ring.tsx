"use client";

/**
 * The assistant's ring (lib/ring), as a React component.
 *
 *   <Ring state="thinking" />                waiting for the answer
 *   <Ring state="speaking" pulse={n} />      the answer streaming in: bump `pulse`
 *                                            on every piece and the ring "speaks"
 *   <Ring live={voice.presence} />           a voice conversation (hooks/use-voice):
 *                                            while it's on, it drives the ring with
 *                                            the real voice, over `state`
 */

import { useEffect, useRef } from "react";

import { createRingCanvas, drawRing } from "@/lib/ring/ring";
import { N_SAMPLES, type Presence, type PresenceState, VoiceSignal } from "@/lib/ring/voice";

export function Ring({
  state = "idle",
  pulse = 0,
  size = 220,
  name = "JARVIS",
  live,
  className,
}: {
  state?: PresenceState;
  pulse?: number;
  size?: number;
  name?: string;
  live?: React.RefObject<Presence | null>;
  className?: string;
}) {
  const canvas = useRef<HTMLCanvasElement>(null);
  const chat = useRef({ state, energy: 0 });

  useEffect(() => {
    chat.current.state = state;
  }, [state]);

  // every new piece of the answer is a syllable
  useEffect(() => {
    if (pulse) chat.current.energy = Math.min(1, chat.current.energy + 0.55);
  }, [pulse]);

  useEffect(() => {
    if (!canvas.current) return;
    const rc = createRingCanvas(canvas.current);
    const voice = new VoiceSignal();
    let last = performance.now();
    let raf = 0;
    const frame = (now: number) => {
      const dt = Math.min(0.1, (now - last) / 1000);
      last = now;
      const l = chat.current;
      l.energy *= Math.exp(-dt * 3.5);
      const t = now / 1000;
      const wave =
        l.state === "speaking"
          ? Array.from({ length: N_SAMPLES }, (_, i) => {
              const v = Math.sin(i * 0.55 + t * 9) * 0.6 + Math.sin(i * 1.7 - t * 13) * 0.4;
              return Math.abs(v) * 0.3 * (0.12 + 0.88 * l.energy);
            })
          : null;
      voice.set(live?.current ?? { state: l.state, mood: "green", wave });
      voice.tick(dt);
      drawRing(rc, voice, name, size / 520, false);
      raf = requestAnimationFrame(frame);
    };
    raf = requestAnimationFrame(frame);
    return () => cancelAnimationFrame(raf);
  }, [name, size, live]);

  return <canvas ref={canvas} className={className} style={{ width: size, height: size }} aria-hidden />;
}
