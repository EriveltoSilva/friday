/**
 * The assistant's voice: a live conversation with Gemini Live, straight
 * from the browser.
 *
 *   1. ask our backend for a one-use token (hooks.getToken: in the web app,
 *      POST /api/voice/web-token); the backend locks the model, persona,
 *      voice, language and tools into it
 *   2. open the Live session with that token
 *   3. microphone -> 16 kHz 16-bit PCM chunks -> sendRealtimeInput
 *   4. the model's 24 kHz PCM audio is scheduled back to back on the
 *      speakers; "interrupted" (you talked over it) stops it at once
 *   5. tool calls (end_conversation here; the stage's in the desktop app)
 *      run and their results go back with sendToolResponse
 *
 * It also tells the ring what is happening (listening / thinking /
 * speaking + the live waveform), and the page what was said (captions).
 *
 * Sessions: the server drops each connection every ~10 min (goAway
 * first); we reconnect with a fresh token and the resumption handle, so
 * the conversation carries on. With nobody talking for IDLE_MS the
 * session closes itself (it costs money while open).
 */

import type { LiveServerMessage, Session } from "@google/genai";
import type { Presence } from "@/lib/ring/voice";

const IN_RATE = 16000;
const OUT_RATE = 24000;
const CHUNK = 1600; // 100 ms of microphone per message
const IDLE_MS = 120_000;
const TALKING_RMS = 0.02; // microphone level that counts as "you are talking"

export type LiveStatus = "off" | "connecting" | "on";

export interface LiveHooks {
  getToken: () => Promise<{ token: string; model: string }>;
  onPresence: (p: Presence | null) => void; // null = not in a conversation
  onCaption: (who: "user" | "assistant", text: string) => void;
  /** A turn ended (answered, interrupted or the conversation stopped): what was said, for the history. */
  onTurn?: (user: string, assistant: string) => void;
  onTool?: (name: string, args: Record<string, unknown>) => Promise<unknown>;
  onStatus: (status: LiveStatus, detail?: string) => void;
}

// Runs on the audio thread: float samples -> 16-bit PCM in 100 ms chunks, plus their loudness.
const MIC_WORKLET = `
class MicPcm16 extends AudioWorkletProcessor {
  constructor() { super(); this.buf = new Int16Array(${CHUNK}); this.n = 0; this.sum = 0; }
  process(inputs) {
    const ch = inputs[0] && inputs[0][0];
    if (!ch) return true;
    for (let i = 0; i < ch.length; i++) {
      const s = Math.max(-1, Math.min(1, ch[i]));
      this.buf[this.n++] = s < 0 ? s * 0x8000 : s * 0x7fff;
      this.sum += s * s;
      if (this.n === this.buf.length) {
        this.port.postMessage({ pcm: this.buf.buffer, rms: Math.sqrt(this.sum / this.n) }, [this.buf.buffer]);
        this.buf = new Int16Array(${CHUNK}); this.n = 0; this.sum = 0;
      }
    }
    return true;
  }
}
registerProcessor("mic-pcm16", MicPcm16);
`;

export class LiveVoice {
  status: LiveStatus = "off";

  private session: Session | null = null;
  private handle: string | null = null; // resumes the conversation after a reconnect
  private generation = 0; // bumps on every (re)connect: stale callbacks check it
  private stopping = false;

  private mic: { ctx: AudioContext; stream: MediaStream; node: AudioWorkletNode } | null = null;
  private micRms = 0;
  private lastTalkT = 0;

  private out: { ctx: AudioContext; gain: GainNode; analyser: AnalyserNode; buf: Float32Array<ArrayBuffer> } | null = null;
  private playEnd = 0; // when the queued audio finishes (out.ctx time)
  private sources = new Set<AudioBufferSourceNode>();

  private waiting = false; // you finished talking, the answer has not started
  private heardT = 0; // last transcription of your speech
  private endAfterTurn = false; // end_conversation was called
  private endReady = false; // ...and the goodbye has been said
  private lastActivity = 0;
  private ticker = 0;
  private pending: string | null = null; // a request made before the session was open
  private captions = { user: "", assistant: "" };
  private turnOpen = { user: false, assistant: false };
  private saved = { user: true, assistant: true }; // already handed to onTurn

  constructor(private readonly hooks: LiveHooks) {}

  async start(): Promise<void> {
    if (this.status !== "off") return;
    this.stopping = false;
    this.endAfterTurn = false;
    this.endReady = false;
    this.handle = null;
    this.saved = { user: true, assistant: true };
    this.setStatus("connecting");
    try {
      await this.openAudio();
      await this.connect();
      this.lastActivity = performance.now();
      // a timer, not requestAnimationFrame: the conversation goes on while the page is hidden
      this.ticker = window.setInterval(() => this.tick(), 33);
      this.setStatus("on");
    } catch (err) {
      this.stop(err instanceof Error ? err.message : String(err));
    }
  }

  /**
   * Ask something in text, as if it had been said (e.g. "summarize this"
   * when a card is squeezed). `caption` is what the captions show for it.
   * Works while connecting too: it goes out as soon as the session opens.
   */
  ask(text: string, caption: string): void {
    const now = performance.now();
    this.lastActivity = now;
    this.heardT = now;
    this.waiting = true;
    this.turnOpen.user = false;
    this.caption("user", caption);
    this.endTurn("user");
    if (this.session) this.session.sendRealtimeInput({ text });
    else this.pending = text;
  }

  stop(reason?: string): void {
    this.stopping = true;
    this.pending = null;
    this.saveTurn(); // what was said before stopping still counts
    this.generation++;
    window.clearInterval(this.ticker);
    this.session?.close();
    this.session = null;
    this.flushPlayback();
    this.mic?.stream.getTracks().forEach((t) => t.stop());
    void this.mic?.ctx.close();
    void this.out?.ctx.close();
    this.mic = null;
    this.out = null;
    this.hooks.onPresence(null);
    this.setStatus("off", reason);
  }

  // ---------------------------------------------------------------- connection

  private async connect(): Promise<void> {
    const { token, model } = await this.hooks.getToken();
    const { GoogleGenAI, Modality } = await import("@google/genai");
    const ai = new GoogleGenAI({ apiKey: token, httpOptions: { apiVersion: "v1beta" } });
    const gen = ++this.generation;
    this.session = await ai.live.connect({
      model,
      // everything else (persona, voice, tools...) is locked into the token by the backend
      config: {
        responseModalities: [Modality.AUDIO],
        sessionResumption: this.handle ? { handle: this.handle } : {},
      },
      callbacks: {
        onmessage: (m) => gen === this.generation && this.onMessage(m),
        onerror: (e) => gen === this.generation && console.warn("live error", e),
        onclose: (e) => gen === this.generation && this.onClose(e.reason),
      },
    });
    if (this.pending) {
      this.session.sendRealtimeInput({ text: this.pending });
      this.pending = null;
    }
  }

  /** The server closed the connection: carry on in a new one, unless we meant it. */
  private onClose(reason: string): void {
    if (this.stopping) return;
    console.warn("live: connection closed", reason);
    if (!this.handle) return this.stop(reason || "a ligação fechou");
    void this.reconnect();
  }

  private async reconnect(): Promise<void> {
    const old = this.session;
    this.session = null;
    this.generation++; // the old session's callbacks go quiet
    old?.close();
    try {
      await this.connect();
    } catch (err) {
      this.stop(err instanceof Error ? err.message : String(err));
    }
  }

  // ---------------------------------------------------------------- audio in / out

  private async openAudio(): Promise<void> {
    const stream = await navigator.mediaDevices.getUserMedia({
      // echo cancellation: the assistant must not hear itself in the speakers
      audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true, channelCount: 1 },
    });
    const ctx = new AudioContext({ sampleRate: IN_RATE }); // the browser resamples the mic for us
    const url = URL.createObjectURL(new Blob([MIC_WORKLET], { type: "text/javascript" }));
    await ctx.audioWorklet.addModule(url);
    URL.revokeObjectURL(url);
    const node = new AudioWorkletNode(ctx, "mic-pcm16");
    node.port.onmessage = (e: MessageEvent<{ pcm: ArrayBuffer; rms: number }>) => this.onMic(e.data.pcm, e.data.rms);
    const mute = ctx.createGain();
    mute.gain.value = 0; // keep the node pulled by the graph, never audible
    ctx.createMediaStreamSource(stream).connect(node).connect(mute).connect(ctx.destination);
    this.mic = { ctx, stream, node };

    const octx = new AudioContext({ sampleRate: OUT_RATE });
    const gain = octx.createGain();
    const analyser = octx.createAnalyser();
    analyser.fftSize = 512;
    gain.connect(analyser).connect(octx.destination);
    this.out = { ctx: octx, gain, analyser, buf: new Float32Array(analyser.fftSize) };
    void ctx.resume();
    void octx.resume();
  }

  private onMic(pcm: ArrayBuffer, rms: number): void {
    this.micRms = rms;
    const now = performance.now();
    if (rms > TALKING_RMS) {
      this.lastTalkT = now;
      this.lastActivity = now;
    }
    this.session?.sendRealtimeInput({ audio: { data: toBase64(pcm), mimeType: `audio/pcm;rate=${IN_RATE}` } });
  }

  private play(base64: string): void {
    const out = this.out;
    if (!out) return;
    const bytes = fromBase64(base64);
    const pcm = new Int16Array(bytes.buffer, bytes.byteOffset, bytes.byteLength >> 1);
    const buffer = out.ctx.createBuffer(1, pcm.length, OUT_RATE);
    const ch = buffer.getChannelData(0);
    for (let i = 0; i < pcm.length; i++) ch[i] = pcm[i] / 32768;
    const src = out.ctx.createBufferSource();
    src.buffer = buffer;
    src.connect(out.gain);
    // back to back with what is queued (a tiny lead when starting fresh)
    const at = Math.max(out.ctx.currentTime + 0.03, this.playEnd);
    src.start(at);
    this.playEnd = at + buffer.duration;
    this.sources.add(src);
    src.onended = () => this.sources.delete(src);
  }

  /** Stop talking now (you interrupted, or the session ended). */
  private flushPlayback(): void {
    for (const s of this.sources) {
      try {
        s.stop();
      } catch {
        // already finished
      }
    }
    this.sources.clear();
    this.playEnd = 0;
  }

  private speaking(): boolean {
    return !!this.out && this.out.ctx.currentTime < this.playEnd;
  }

  // ---------------------------------------------------------------- the server

  private onMessage(m: LiveServerMessage): void {
    if (m.sessionResumptionUpdate?.resumable && m.sessionResumptionUpdate.newHandle) {
      this.handle = m.sessionResumptionUpdate.newHandle;
    }
    if (m.goAway) void this.reconnect(); // this connection is about to end

    if (m.toolCall?.functionCalls?.length) {
      this.lastActivity = performance.now();
      void this.runTools(m.toolCall.functionCalls);
    }

    const sc = m.serverContent;
    if (!sc) return;
    if (sc.interrupted) {
      this.flushPlayback();
      this.saveTurn(); // the answer up to where you cut in
      this.endTurn("assistant");
    }
    if (sc.inputTranscription?.text) {
      this.heardT = performance.now();
      this.waiting = true;
      this.caption("user", sc.inputTranscription.text);
    }
    for (const part of sc.modelTurn?.parts ?? []) {
      if (part.inlineData?.data) {
        this.waiting = false;
        this.lastActivity = performance.now();
        this.play(part.inlineData.data);
      }
    }
    if (sc.outputTranscription?.text) {
      this.endTurn("user");
      this.caption("assistant", sc.outputTranscription.text);
    }
    if (sc.turnComplete) {
      this.waiting = false;
      if (this.endAfterTurn) this.endReady = true;
      this.endTurn("user");
      this.endTurn("assistant");
      this.saveTurn();
    }
  }

  private async runTools(calls: { id?: string; name?: string; args?: Record<string, unknown> }[]): Promise<void> {
    const functionResponses = [];
    for (const call of calls) {
      const name = call.name ?? "";
      let result: unknown;
      try {
        if (name === "end_conversation") {
          this.endAfterTurn = true;
          result = "ok, a conversa termina depois desta resposta";
        } else if (this.hooks.onTool) {
          result = await this.hooks.onTool(name, call.args ?? {});
        } else {
          result = { error: `não conheço a ferramenta ${name}` };
        }
      } catch (err) {
        result = { error: err instanceof Error ? err.message : String(err) };
      }
      functionResponses.push({ id: call.id, name, response: { result } });
    }
    this.session?.sendToolResponse({ functionResponses });
  }

  // ---------------------------------------------------------------- what the ring and page see

  /** ~30x a second: the state for the ring, the waveform, the idle timeout. */
  private tick(): void {
    const now = performance.now();
    let state: Presence["state"] = "listening";
    let wave: number[] | null = null;
    if (this.speaking()) {
      state = "speaking";
      wave = this.waveform();
    } else if (this.waiting && now - this.lastTalkT > 250 && now - this.heardT < 15000) {
      state = "thinking"; // you stopped, it has not answered yet
    } else if (this.endReady) {
      return this.stop(); // the goodbye finished playing
    }
    this.hooks.onPresence({ state, mood: "green", wave });
    if (now - this.lastActivity > IDLE_MS && !this.speaking()) this.stop("conversa fechada por inatividade");
  }

  /** 64 loudness samples (0..1) of what is playing right now. */
  private waveform(): number[] {
    const out = this.out!;
    out.analyser.getFloatTimeDomainData(out.buf);
    const step = out.buf.length / 64;
    return Array.from({ length: 64 }, (_, i) => Math.min(1, Math.abs(out.buf[Math.floor(i * step)])));
  }

  /** Transcriptions arrive in pieces: build each turn's text up, then start afresh. */
  private caption(who: "user" | "assistant", piece: string): void {
    if (!this.turnOpen[who]) {
      this.captions[who] = "";
      this.turnOpen[who] = true;
      this.saved[who] = false;
      if (who === "user") this.hooks.onCaption("assistant", ""); // a new question: the old answer goes
    }
    this.captions[who] += piece;
    this.hooks.onCaption(who, this.captions[who].trim());
  }

  /** Hand the turn to onTurn once there is an answer (the question alone waits for it). */
  private saveTurn(): void {
    const assistant = this.captions.assistant.trim();
    if (!assistant || this.saved.assistant) return;
    const user = this.saved.user ? "" : this.captions.user.trim();
    this.saved = { user: true, assistant: true };
    this.hooks.onTurn?.(user, assistant);
  }

  private endTurn(who: "user" | "assistant"): void {
    this.turnOpen[who] = false;
  }

  private setStatus(status: LiveStatus, detail?: string): void {
    this.status = status;
    this.hooks.onStatus(status, detail);
  }
}

function toBase64(buf: ArrayBuffer): string {
  const bytes = new Uint8Array(buf);
  let bin = "";
  for (let i = 0; i < bytes.length; i += 0x8000) bin += String.fromCharCode(...bytes.subarray(i, i + 0x8000));
  return btoa(bin);
}

function fromBase64(b64: string): Uint8Array {
  const bin = atob(b64);
  const bytes = new Uint8Array(bin.length);
  for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
  return bytes;
}
