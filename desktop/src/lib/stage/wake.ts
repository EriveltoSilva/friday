/**
 * Listening for the wake phrase ("olá BAIO"), when the user turned it on in Definições.
 * Everything stays on this PC: short pieces of speech are read by the local speech
 * model (electron/voice: Parakeet), never sent anywhere, and only the phrase matters
 * (lib/common/voice/wake.ts). Hearing it starts a conversation; what was said after the
 * name in the same breath is its first question.
 *
 * Safeguards:
 *  - only with the local model downloaded (the caller checks) and a working microphone;
 *  - paused while a conversation is on (the BAIO doesn't wake itself), and for a moment
 *    after it ends (RESUME_MS) or after it woke (COOLDOWN_MS);
 *  - a microphone that fails is tried again later and later (5 s up to 10 min);
 *  - the log says what happened, never what was said.
 */

import { MIC_WORKLET } from "@/lib/common/voice/live.ts";
import { Vad, toWav } from "@/lib/common/voice/classic.ts";
import { wakeFrom } from "@/lib/common/voice/wake.ts";

const RATE = 16000;
// 100 ms chunks: read at the first pause of 0.7 s, or after 2.5 s
const WAKE_TIMING = { start: 2, endQuiet: 7, max: 25, pre: 3, minVoiced: 3 };
const RESUME_MS = 1000;
const COOLDOWN_MS = 2000;
const RETRY_FIRST_MS = 5000;
const RETRY_LAST_MS = 600_000;

export interface WakeHooks {
  transcribe: (wav: ArrayBuffer) => Promise<string>;
  onWake: (rest: string) => void;
  onListening: (on: boolean) => void; // for the indicator
}

export class WakeListener {
  private readonly hooks: WakeHooks;
  private name = "BAIO";
  private wanted = false; // turned on (and not paused)
  private paused = false;
  private mic: { ctx: AudioContext; stream: MediaStream } | null = null;
  private vad = new Vad(WAKE_TIMING);
  private reading = false; // one piece at a time
  private quietUntil = 0;
  private retryMs = RETRY_FIRST_MS;
  private timer = 0;

  constructor(hooks: WakeHooks) {
    this.hooks = hooks;
  }

  get listening(): boolean {
    return !!this.mic;
  }

  /** Turn it on (or change the name); off with stop(). */
  start(name: string): void {
    this.name = name || "BAIO";
    this.wanted = true;
    void this.open();
  }

  stop(): void {
    this.wanted = false;
    this.close();
  }

  /** A conversation started: the microphone is the conversation's now. */
  pause(): void {
    this.paused = true;
    this.close();
  }

  /** The conversation ended: back to listening, after a moment. */
  resume(): void {
    this.paused = false;
    this.quietUntil = Math.max(this.quietUntil, performance.now() + RESUME_MS);
    window.clearTimeout(this.timer);
    this.timer = window.setTimeout(() => void this.open(), RESUME_MS);
  }

  private async open(): Promise<void> {
    if (!this.wanted || this.paused || this.mic) return;
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 },
      });
      if (!this.wanted || this.paused) {
        stream.getTracks().forEach((t) => t.stop());
        return;
      }
      const ctx = new AudioContext({ sampleRate: RATE });
      const url = URL.createObjectURL(new Blob([MIC_WORKLET], { type: "text/javascript" }));
      await ctx.audioWorklet.addModule(url);
      URL.revokeObjectURL(url);
      const node = new AudioWorkletNode(ctx, "mic-pcm16");
      node.port.onmessage = (e: MessageEvent<{ pcm: ArrayBuffer; rms: number }>) =>
        this.onMic(new Int16Array(e.data.pcm), e.data.rms);
      const mute = ctx.createGain();
      mute.gain.value = 0;
      ctx.createMediaStreamSource(stream).connect(node).connect(mute).connect(ctx.destination);
      this.mic = { ctx, stream };
      this.vad = new Vad(WAKE_TIMING);
      this.retryMs = RETRY_FIRST_MS;
      this.hooks.onListening(true);
      console.info("wake: a ouvir");
    } catch (err) {
      console.warn(`wake: microfone indisponível (${err instanceof Error ? err.name : "erro"}); nova tentativa em ${this.retryMs / 1000}s`);
      window.clearTimeout(this.timer);
      this.timer = window.setTimeout(() => void this.open(), this.retryMs);
      this.retryMs = Math.min(this.retryMs * 2, RETRY_LAST_MS);
    }
  }

  private close(): void {
    window.clearTimeout(this.timer);
    if (!this.mic) return;
    this.mic.stream.getTracks().forEach((t) => t.stop());
    void this.mic.ctx.close();
    this.mic = null;
    this.hooks.onListening(false);
  }

  private onMic(pcm: Int16Array, rms: number): void {
    const ev = this.vad.feed(pcm, rms);
    if (ev?.kind !== "end" || this.reading || performance.now() < this.quietUntil) return;
    void this.read(ev.audio);
  }

  private async read(audio: Int16Array): Promise<void> {
    this.reading = true;
    try {
      const text = await this.hooks.transcribe(await toWav(audio).arrayBuffer());
      const woke = text ? wakeFrom(text, this.name) : null;
      console.info(`wake: ${text.split(/\s+/).filter(Boolean).length} palavras, ${woke ? "ativou" : "não ativou"}`);
      if (woke && this.mic && !this.paused) {
        this.quietUntil = performance.now() + COOLDOWN_MS;
        this.hooks.onWake(woke.rest);
      }
    } catch (err) {
      console.warn(`wake: não consegui ler (${err instanceof Error ? err.name : "erro"})`);
    } finally {
      this.reading = false;
    }
  }
}
