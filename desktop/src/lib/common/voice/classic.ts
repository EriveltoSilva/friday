/**
 * The classic voice: no Google. The microphone, a voice detector here, speech to text
 * (on our server, or on this PC in the desktop), the TEXT agent (the same answers,
 * tools and confirmations as typing), and the answer said a sentence at a time
 * (Piper on the server, or the system's voice as a last resort).
 *
 *   mic -> Vad -> utterance (WAV) -> hooks.transcribe -> hooks.ask (streams the answer)
 *       -> SpeechText (sentences) -> hooks.speak (WAV, or null) -> speakers
 *
 * Talking while it speaks stops it at once (the detector asks for a louder voice then,
 * so the speakers don't trip it) and what you say next is the next question; the
 * answer that was cut still ends up written in the conversation.
 *
 * Same surface as LiveVoice (start, stop, status, note), so a page can use either.
 */

import { MIC_WORKLET, classify, failureLine, type LivePresence, type LiveStatus, type VoiceFailure } from "./live.ts";
import { SpeechText } from "./speech.ts";

const RATE = 16000;
const IDLE_MS = 120_000;

/** What the text agent sends back while it answers, as far as the voice cares. */
export type ClassicEvent =
  | { type: "delta"; text: string }
  | { type: "confirm"; label: string }
  | { type: "error"; detail: string };

export interface ClassicHooks {
  /** A 16 kHz mono WAV -> what was said ("" for nothing). */
  transcribe: (wav: Blob, signal: AbortSignal) => Promise<string>;
  /** A sentence -> a WAV to play, or null to say it with the system's voice. */
  speak: (text: string, signal: AbortSignal) => Promise<ArrayBuffer | null>;
  /** Ask the text agent; resolves when the answer ended. */
  ask: (text: string, onEvent: (e: ClassicEvent) => void) => Promise<void>;
  onPresence: (p: LivePresence | null) => void;
  onCaption: (who: "user" | "assistant", text: string) => void;
  onStatus: (status: LiveStatus, detail?: string, failure?: VoiceFailure) => void;
}

/**
 * A voice detector on the microphone's loudness, with a noise floor that follows the
 * room: speech starts after START chunks above the threshold (with PRE chunks from
 * before, so the first syllable isn't lost) and ends after END_QUIET quiet chunks, or
 * at MAX chunks. `min` is the least loudness that counts as a voice.
 */
export interface VadTiming {
  start: number; // chunks above the threshold to start
  endQuiet: number; // quiet chunks that end what was said
  max: number; // chunks at most
  pre: number; // chunks kept from before the start
  minVoiced: number; // fewer voiced chunks: a cough, a click
}

export class Vad {
  // 100 ms chunks: 200 ms to start, 1.5 s of quiet to end, 60 s at most
  static TALK: VadTiming = { start: 2, endQuiet: 15, max: 600, pre: 3, minVoiced: 4 };

  min = 0.015;
  readonly t: VadTiming;
  floor = 0.008;
  private loud = 0;
  private quiet = 0;
  private voiced = 0;
  private pre: Int16Array[] = [];
  private said: Int16Array[] | null = null;

  constructor(timing: VadTiming = Vad.TALK) {
    this.t = timing;
  }

  get speaking(): boolean {
    return this.said !== null;
  }

  feed(pcm: Int16Array, rms: number): { kind: "start" } | { kind: "end"; audio: Int16Array } | null {
    const threshold = Math.max(this.min, this.floor * 3);
    const above = rms >= threshold;
    if (!this.said) {
      if (!above) this.floor += (rms - this.floor) * (rms < this.floor ? 0.2 : 0.05);
      this.pre.push(pcm);
      if (this.pre.length > this.t.pre + this.t.start) this.pre.shift();
      this.loud = above ? this.loud + 1 : 0;
      if (this.loud < this.t.start) return null;
      this.said = this.pre;
      this.pre = [];
      this.quiet = 0;
      this.voiced = this.loud;
      return { kind: "start" };
    }
    this.said.push(pcm);
    if (rms >= threshold * 0.6) {
      this.quiet = 0;
      this.voiced++;
    } else this.quiet++;
    if (this.quiet < this.t.endQuiet && this.said.length < this.t.max) return null;
    return this.close();
  }

  /** End what is being said now (the push-to-talk key was let go). */
  cut(): { kind: "end"; audio: Int16Array } | null {
    return this.said ? this.close() : null;
  }

  private close(): { kind: "end"; audio: Int16Array } | null {
    const chunks = this.said!;
    this.said = null;
    this.loud = 0;
    if (this.voiced < this.t.minVoiced) return null;
    const audio = new Int16Array(chunks.reduce((n, c) => n + c.length, 0));
    let at = 0;
    for (const c of chunks) {
      audio.set(c, at);
      at += c.length;
    }
    return { kind: "end", audio };
  }
}

/** 16-bit PCM -> a WAV file. */
export function toWav(pcm: Int16Array, rate = RATE): Blob {
  const head = new DataView(new ArrayBuffer(44));
  const text = (at: number, s: string) => [...s].forEach((c, i) => head.setUint8(at + i, c.charCodeAt(0)));
  text(0, "RIFF");
  head.setUint32(4, 36 + pcm.byteLength, true);
  text(8, "WAVEfmt ");
  head.setUint32(16, 16, true);
  head.setUint16(20, 1, true); // PCM
  head.setUint16(22, 1, true); // mono
  head.setUint32(24, rate, true);
  head.setUint32(28, rate * 2, true);
  head.setUint16(32, 2, true);
  head.setUint16(34, 16, true);
  text(36, "data");
  head.setUint32(40, pcm.byteLength, true);
  return new Blob([head.buffer, pcm.buffer as ArrayBuffer], { type: "audio/wav" });
}

export class ClassicVoice {
  status: LiveStatus = "off";

  private readonly hooks: ClassicHooks;
  private vad = new Vad();
  private mic: { ctx: AudioContext; stream: MediaStream } | null = null;
  private out: { ctx: AudioContext; analyser: AnalyserNode; buf: Float32Array<ArrayBuffer> } | null = null;
  private source: AudioBufferSourceNode | null = null;
  private systemVoice = false; // speechSynthesis is talking
  private queue: { text: string; audio: Promise<ArrayBuffer | null> }[] = [];
  private playing = false;
  private answer = 0; // bumps when an answer is cut: its sentences go quiet
  private speaks = new AbortController();
  private thinking = false;
  private finishing = false; // stop once the answer has been said
  private said = "";
  private lastActivity = 0;
  private ticker = 0;

  constructor(hooks: ClassicHooks) {
    this.hooks = hooks;
  }

  async start(): Promise<void> {
    if (this.status !== "off") return;
    this.finishing = false;
    this.setStatus("connecting");
    try {
      await this.openAudio();
      this.lastActivity = performance.now();
      this.ticker = window.setInterval(() => this.tick(), 33);
      this.setStatus("on");
    } catch (err) {
      this.fail(err instanceof Error ? `${err.name} ${err.message}` : String(err));
    }
  }

  /** The classic voice has no model listening between questions: notes stay on screen. */
  note(): void {}

  stop(reason?: string, failure?: VoiceFailure): void {
    if (this.status === "off") return;
    window.clearInterval(this.ticker);
    this.interrupt();
    this.mic?.stream.getTracks().forEach((t) => t.stop());
    void this.mic?.ctx.close();
    void this.out?.ctx.close();
    this.mic = null;
    this.out = null;
    this.vad = new Vad();
    this.thinking = false;
    this.hooks.onPresence(null);
    this.setStatus("off", reason, failure);
  }

  private fail(reason: string): void {
    console.warn("voz clássica:", reason);
    const kind = classify(reason);
    this.stop(failureLine(kind, reason), kind);
  }

  // ---------------------------------------------------------------- audio

  private async openAudio(): Promise<void> {
    const stream = await navigator.mediaDevices.getUserMedia({
      audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 },
    });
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

    const octx = new AudioContext();
    const analyser = octx.createAnalyser();
    analyser.fftSize = 512;
    analyser.connect(octx.destination);
    this.out = { ctx: octx, analyser, buf: new Float32Array(analyser.fftSize) };
    void ctx.resume();
    void octx.resume();
  }

  private onMic(pcm: Int16Array, rms: number): void {
    // while it speaks, only a clearly louder voice counts (its own, from the speakers, doesn't)
    this.vad.min = this.speaking() ? 0.04 : 0.015;
    const ev = this.vad.feed(pcm, rms);
    if (!ev) return;
    this.lastActivity = performance.now();
    if (ev.kind === "start") {
      if (this.speaking() || this.queue.length) this.interrupt();
      return;
    }
    void this.hear(ev.audio);
  }

  private async hear(audio: Int16Array): Promise<void> {
    this.thinking = true;
    let text: string;
    try {
      text = (await this.hooks.transcribe(toWav(audio), new AbortController().signal)).trim();
    } catch (err) {
      return this.fail(err instanceof Error ? err.message : String(err));
    }
    if (this.status === "off") return;
    if (!text) {
      this.thinking = false;
      return;
    }
    await this.askText(text);
  }

  /** Stop after the next answer has been said (push to talk: the key was let go). */
  finishAfterAnswer(): void {
    this.finishing = true;
    const said = this.vad.cut();
    if (said) void this.hear(said.audio);
  }

  /** A question already in words (the wake phrase's rest, a squeezed card's summary). */
  async askText(text: string, caption = text): Promise<void> {
    this.thinking = true;
    this.lastActivity = performance.now();
    this.interrupt(); // a new question: whatever was still being said of the last one stops
    this.hooks.onCaption("user", caption);
    this.hooks.onCaption("assistant", "");
    this.said = "";
    const id = this.answer;
    const sentences = new SpeechText((s) => id === this.answer && this.enqueue(s));
    try {
      await this.hooks.ask(text, (e) => {
        if (id !== this.answer) return;
        if (e.type === "delta") sentences.push(e.text);
        else if (e.type === "confirm") this.enqueue(`Preciso que confirmes no ecrã: ${e.label}.`);
        else this.enqueue(e.detail);
      });
      sentences.flush();
    } catch (err) {
      this.enqueue(err instanceof Error ? err.message : "A pergunta falhou.");
    } finally {
      if (id === this.answer && !this.queue.length && !this.playing) this.thinking = false;
    }
  }

  /** A sentence to say: its audio is fetched now, while the ones before it play. */
  private enqueue(text: string): void {
    const signal = this.speaks.signal;
    const audio = this.hooks.speak(text, signal).catch(() => null);
    this.queue.push({ text, audio });
    void this.playQueue();
  }

  private async playQueue(): Promise<void> {
    if (this.playing) return;
    this.playing = true;
    const id = this.answer;
    while (this.queue.length && id === this.answer && this.out) {
      const { text, audio } = this.queue.shift()!;
      const wav = await audio;
      if (id !== this.answer || !this.out) break;
      this.thinking = false;
      this.said = `${this.said} ${text}`.trim();
      this.hooks.onCaption("assistant", this.said);
      this.lastActivity = performance.now();
      if (wav) await this.playWav(wav);
      else await this.sayWithSystem(text);
    }
    this.playing = false;
    if (this.queue.length && id !== this.answer) void this.playQueue();
  }

  private async playWav(wav: ArrayBuffer): Promise<void> {
    const out = this.out!;
    let buffer: AudioBuffer;
    try {
      buffer = await out.ctx.decodeAudioData(wav.slice(0));
    } catch {
      return;
    }
    await new Promise<void>((done) => {
      const src = out.ctx.createBufferSource();
      src.buffer = buffer;
      src.connect(out.analyser);
      src.onended = () => {
        if (this.source === src) this.source = null;
        done();
      };
      this.source = src;
      src.start();
    });
  }

  /** The last resort: the browser's (or the system's) own voice, in Portuguese if it has one. */
  private sayWithSystem(text: string): Promise<void> {
    if (typeof speechSynthesis === "undefined") return Promise.resolve();
    return new Promise((done) => {
      const u = new SpeechSynthesisUtterance(text);
      const voices = speechSynthesis.getVoices();
      u.voice = voices.find((v) => v.lang === "pt-PT") ?? voices.find((v) => v.lang.startsWith("pt")) ?? null;
      u.lang = u.voice?.lang ?? "pt-PT";
      u.onend = u.onerror = () => {
        this.systemVoice = false;
        done();
      };
      this.systemVoice = true;
      speechSynthesis.speak(u);
    });
  }

  /** Stop talking now and forget what was left to say. */
  private interrupt(): void {
    this.answer++;
    this.queue = [];
    this.speaks.abort();
    this.speaks = new AbortController();
    try {
      this.source?.stop();
    } catch {
      // already finished
    }
    this.source = null;
    if (this.systemVoice) speechSynthesis.cancel();
    this.systemVoice = false;
  }

  private speaking(): boolean {
    return !!this.source || this.systemVoice;
  }

  // ---------------------------------------------------------------- the ring

  private tick(): void {
    const now = performance.now();
    let state: LivePresence["state"] = "listening";
    let wave: number[] | null = null;
    if (this.speaking()) {
      state = "speaking";
      if (this.source && this.out) {
        const out = this.out;
        out.analyser.getFloatTimeDomainData(out.buf);
        const step = out.buf.length / 64;
        wave = Array.from({ length: 64 }, (_, i) => Math.min(1, Math.abs(out.buf[Math.floor(i * step)])));
      }
    } else if (this.thinking && !this.vad.speaking) state = "thinking";
    else if (this.finishing && !this.queue.length && !this.playing) return this.stop();
    this.hooks.onPresence({ state, mood: "green", wave });
    const busy = this.thinking || this.speaking() || this.vad.speaking;
    if (!busy && now - this.lastActivity > IDLE_MS) this.stop("Conversa de voz terminada por inatividade.");
  }

  private setStatus(status: LiveStatus, detail?: string, failure?: VoiceFailure): void {
    this.status = status;
    this.hooks.onStatus(status, detail, failure);
  }
}
