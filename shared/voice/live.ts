/**
 * The assistant's voice: a live conversation with Gemini Live, straight from the
 * browser. One client for the web app (frontend/) and the desktop (desktop/): each
 * imports this file as `@shared/voice/live` and hands it two things it can't know,
 * how to get a token and how to open the session (`hooks.getToken`, `hooks.connect`,
 * which wraps @google/genai there; this file imports nothing).
 *
 *   1. a one-use token from our backend (the model, persona, voice, language and
 *      tools are locked into it), plus the names of the slow tools
 *   2. microphone -> 16 kHz 16-bit PCM chunks -> sendRealtimeInput
 *   3. the model's 24 kHz PCM audio is scheduled back to back on the speakers
 *   4. tool calls run in two groups at once, quick and slow, each answered with one
 *      sendToolResponse; the slow ones are NON_BLOCKING (the voice keeps talking) and
 *      a toolCallCancellation aborts them without an answer
 *
 * Talking over it: the server stops the answer when it hears you ("interrupted"),
 * but that takes a round trip. Here, when the microphone stays loud (CUT_IN) while
 * the assistant speaks, its audio stops at once and what is still on its way from
 * the cut answer is dropped.
 *
 * Notes (`note(text)`): something the app wants the assistant to say (a procedure
 * waiting for a yes, work finished in the background). They wait for a calm moment:
 * nobody talking, nothing playing, no tool running.
 *
 * Sessions: the server drops each connection every ~10 min (goAway first); we
 * reconnect with a fresh token and the resumption handle, so the conversation
 * carries on. With nobody talking for IDLE_MS it closes itself (it costs money).
 * When it ends because something failed, the reason is classified (`classify`) so
 * the page can offer the way out: carry on in text, or the classic voice.
 */

const IN_RATE = 16000;
const OUT_RATE = 24000;
export const CHUNK = 1600; // 100 ms of microphone per message
const IDLE_MS = 120_000;
const TALKING_RMS = 0.02; // microphone level that counts as "you are talking"
const CUT_IN = { rms: 0.04, holdMs: 150 }; // that loud for that long while it speaks: stop it
const CALM_MS = 1500; // nobody talked for this long: a note may go in

export type LiveStatus = "off" | "connecting" | "on";
export type VoiceFailure = "key" | "quota" | "network" | "dropped" | "mic" | "other";

export interface LivePresence {
  state: "idle" | "listening" | "thinking" | "speaking";
  mood: string;
  wave: number[] | null;
}

/** What this client needs from a Live message (a subset of @google/genai's LiveServerMessage). */
export interface LiveMessage {
  sessionResumptionUpdate?: { resumable?: boolean; newHandle?: string };
  goAway?: unknown;
  toolCall?: { functionCalls?: ToolCall[] };
  toolCallCancellation?: { ids?: string[] };
  serverContent?: {
    interrupted?: boolean;
    turnComplete?: boolean;
    inputTranscription?: { text?: string };
    outputTranscription?: { text?: string };
    modelTurn?: { parts?: { inlineData?: { data?: string } }[] };
  };
}

export interface ToolCall {
  id?: string;
  name?: string;
  args?: Record<string, unknown>;
}

export interface ToolAnswer {
  id?: string;
  name: string;
  response: { result: unknown };
  scheduling?: "WHEN_IDLE"; // a slow tool's answer: say it when there is a pause
}

/** An open Live session, as the host's `connect` gives it. */
export interface LiveSession {
  sendRealtimeInput(input: { audio?: { data: string; mimeType: string }; text?: string }): void;
  sendToolResponse(answer: { functionResponses: ToolAnswer[] }): void;
  close(): void;
}

export interface LiveCallbacks {
  onmessage: (m: LiveMessage) => void;
  onerror: (detail: string) => void;
  onclose: (reason: string) => void;
}

export interface LiveHooks {
  getToken: () => Promise<{ token: string; model: string; slow?: string[] }>;
  connect: (token: string, model: string, handle: string | null, callbacks: LiveCallbacks) => Promise<LiveSession>;
  onPresence: (p: LivePresence | null) => void; // null = not in a conversation
  onCaption: (who: "user" | "assistant", text: string) => void;
  /** A turn ended (answered, interrupted or the conversation stopped): what was said, for the history. */
  onTurn?: (user: string, assistant: string) => void;
  /** Run a tool; `signal` aborts when the model cancels it. */
  onTool?: (name: string, args: Record<string, unknown>, signal: AbortSignal) => Promise<unknown>;
  /** `failure` is set when it stopped because something went wrong. */
  onStatus: (status: LiveStatus, detail?: string, failure?: VoiceFailure) => void;
}

/** Why a voice conversation failed, from the error's words. */
export function classify(reason: string): VoiceFailure {
  if (/notallowed|permission|denied|notfound|notreadable|microfone|microphone|audio device/i.test(reason)) return "mic";
  if (/quota|exhausted|429|rate.?limit/i.test(reason)) return "quota";
  if (/api.?key|unauthenticated|unauthori[sz]ed|\b40[13]\b|GEMINI_API_KEY|recusou/i.test(reason)) return "key";
  if (/failed to fetch|network|offline|econn|timed? ?out|unreachable|\b50[0-4]\b|internal server/i.test(reason)) return "network";
  if (/clos|caiu|dropped|1006|1011/i.test(reason)) return "dropped";
  return "other";
}

/** A short line for the user, for each kind of failure. */
export function failureLine(kind: VoiceFailure, reason = ""): string {
  switch (kind) {
    case "mic":
      return /notfound/i.test(reason) ? "Não encontrei nenhum microfone." : "Sem acesso ao microfone.";
    case "quota":
      return "A voz do Gemini está sem quota neste momento.";
    case "key":
      return "A voz não tem acesso ao Gemini neste momento.";
    case "network":
      return /\b50[0-4]\b|internal server/i.test(reason)
        ? "O servidor do BAIO não respondeu: tenta daqui a pouco."
        : "Sem ligação ao serviço de voz.";
    case "dropped":
      return "A ligação da voz caiu.";
    default:
      return reason || "A voz parou por um erro.";
  }
}

// Runs on the audio thread: float samples -> 16-bit PCM in 100 ms chunks, plus their loudness.
export const MIC_WORKLET = `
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

  private session: LiveSession | null = null;
  private handle: string | null = null; // resumes the conversation after a reconnect
  private generation = 0; // bumps on every (re)connect: stale callbacks check it
  private stopping = false;
  private slow = new Set<string>(); // tools answered as their own, NON_BLOCKING group

  private mic: { ctx: AudioContext; stream: MediaStream; node: AudioWorkletNode } | null = null;
  private lastTalkT = 0;
  private loudSince = 0; // the microphone got loud while the assistant spoke (CUT_IN)
  private dropping = false; // we cut the answer: what is left of it is not played

  private out: { ctx: AudioContext; gain: GainNode; analyser: AnalyserNode; buf: Float32Array<ArrayBuffer> } | null = null;
  private playEnd = 0; // when the queued audio finishes (out.ctx time)
  private sources = new Set<AudioBufferSourceNode>();

  private running = new Map<string, AbortController>(); // tool calls in progress, by id
  private notes: string[] = []; // waiting for a calm moment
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

  private readonly hooks: LiveHooks;

  constructor(hooks: LiveHooks) {
    this.hooks = hooks;
  }

  async start(): Promise<void> {
    if (this.status !== "off") return;
    this.stopping = false;
    this.endAfterTurn = false;
    this.endReady = false;
    this.dropping = false;
    this.handle = null;
    this.notes = [];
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
      this.fail(describe(err));
    }
  }

  /**
   * Ask something in text, as if it had been said (e.g. "summarize this" when a
   * card is squeezed). `caption` is what the captions show for it. Works while
   * connecting too: it goes out as soon as the session opens.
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

  /** Stop after the next answer has been said (push to talk: the key was let go). */
  finishAfterAnswer(): void {
    this.endAfterTurn = true;
  }

  /** Something for the assistant to tell the user, at the next calm moment. */
  note(text: string): void {
    if (this.status !== "off") this.notes.push(text);
  }

  stop(reason?: string, failure?: VoiceFailure): void {
    if (this.status === "off" && !this.session) return;
    this.stopping = true;
    this.pending = null;
    this.saveTurn(); // what was said before stopping still counts
    this.generation++;
    window.clearInterval(this.ticker);
    for (const ctl of this.running.values()) ctl.abort();
    this.running.clear();
    this.session?.close();
    this.session = null;
    this.flushPlayback();
    this.mic?.stream.getTracks().forEach((t) => t.stop());
    void this.mic?.ctx.close();
    void this.out?.ctx.close();
    this.mic = null;
    this.out = null;
    this.hooks.onPresence(null);
    this.setStatus("off", reason, failure);
  }

  private fail(reason: string, kind: VoiceFailure = classify(reason)): void {
    console.warn("live:", reason);
    this.stop(failureLine(kind, reason), kind);
  }

  // ---------------------------------------------------------------- connection

  private async connect(): Promise<void> {
    const { token, model, slow } = await this.hooks.getToken();
    this.slow = new Set(slow ?? []);
    const gen = ++this.generation;
    this.session = await this.hooks.connect(token, model, this.handle, {
      onmessage: (m) => gen === this.generation && this.onMessage(m),
      onerror: (e) => gen === this.generation && console.warn("live error", e),
      onclose: (reason) => gen === this.generation && this.onClose(reason),
    });
    if (this.pending) {
      this.session.sendRealtimeInput({ text: this.pending });
      this.pending = null;
    }
  }

  /** The server closed the connection: carry on in a new one, unless we meant it. */
  private onClose(reason: string): void {
    if (this.stopping) return;
    if (!this.handle) {
      const kind = classify(reason);
      return this.fail(reason || "a ligação fechou", kind === "other" ? "dropped" : kind);
    }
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
      this.fail(describe(err));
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
    const now = performance.now();
    if (rms > TALKING_RMS) {
      this.lastTalkT = now;
      this.lastActivity = now;
    }
    // you talk over it: stop at once, without waiting for the server to notice
    if (this.speaking() && rms >= CUT_IN.rms) {
      if (!this.loudSince) this.loudSince = now;
      else if (now - this.loudSince >= CUT_IN.holdMs) this.cutIn();
    } else {
      this.loudSince = 0;
    }
    // always sent, silence included: the server's own turn detection needs it
    this.session?.sendRealtimeInput({ audio: { data: toBase64(pcm), mimeType: `audio/pcm;rate=${IN_RATE}` } });
  }

  /** Stop the answer here; its late audio is dropped until the server starts a new one. */
  private cutIn(): void {
    this.loudSince = 0;
    this.flushPlayback();
    this.dropping = true;
    this.saveTurn(); // the answer up to where you cut in
    this.endTurn("assistant");
  }

  private play(base64: string): void {
    const out = this.out;
    if (!out || this.dropping) return;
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

  private onMessage(m: LiveMessage): void {
    if (m.sessionResumptionUpdate?.resumable && m.sessionResumptionUpdate.newHandle) {
      this.handle = m.sessionResumptionUpdate.newHandle;
    }
    if (m.goAway) void this.reconnect(); // this connection is about to end

    for (const id of m.toolCallCancellation?.ids ?? []) this.running.get(id)?.abort();
    if (m.toolCall?.functionCalls?.length) {
      this.lastActivity = performance.now();
      void this.runTools(m.toolCall.functionCalls);
    }

    const sc = m.serverContent;
    if (!sc) return;
    if (sc.interrupted) {
      this.dropping = false; // the cut answer is over; what comes next is new
      this.flushPlayback();
      this.saveTurn();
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
    if (sc.outputTranscription?.text && !this.dropping) {
      this.endTurn("user");
      this.caption("assistant", sc.outputTranscription.text);
    }
    if (sc.turnComplete) {
      this.dropping = false;
      this.waiting = false;
      if (this.endAfterTurn) this.endReady = true;
      this.endTurn("user");
      this.endTurn("assistant");
      this.saveTurn();
    }
  }

  /** Quick and slow tools at once, each group answered together. */
  private async runTools(calls: ToolCall[]): Promise<void> {
    const slow = calls.filter((c) => this.slow.has(c.name ?? ""));
    const quick = calls.filter((c) => !this.slow.has(c.name ?? ""));
    await Promise.all([this.runGroup(quick, false), this.runGroup(slow, true)]);
  }

  private async runGroup(calls: ToolCall[], slow: boolean): Promise<void> {
    if (!calls.length) return;
    const answers = (await Promise.all(calls.map((c) => this.runOne(c)))).filter((a): a is ToolAnswer => !!a);
    if (!answers.length || !this.session) return;
    if (slow) answers.forEach((a) => (a.scheduling = "WHEN_IDLE"));
    this.session.sendToolResponse({ functionResponses: answers });
  }

  /** null: cancelled, so no answer goes back. */
  private async runOne(call: ToolCall): Promise<ToolAnswer | null> {
    const name = call.name ?? "";
    const ctl = new AbortController();
    const key = call.id ?? `${name}:${performance.now()}`;
    this.running.set(key, ctl);
    let result: unknown;
    try {
      if (name === "end_conversation") {
        this.endAfterTurn = true;
        result = "ok, a conversa termina depois desta resposta";
      } else if (this.hooks.onTool) {
        result = await this.hooks.onTool(name, call.args ?? {}, ctl.signal);
      } else {
        result = { error: `não conheço a ferramenta ${name}` };
      }
    } catch (err) {
      result = { error: err instanceof Error ? err.message : String(err) };
    } finally {
      this.running.delete(key);
    }
    if (ctl.signal.aborted) return null;
    return { id: call.id, name, response: { result } };
  }

  // ---------------------------------------------------------------- what the ring and page see

  /** ~30x a second: the state for the ring, the waveform, notes, the idle timeout. */
  private tick(): void {
    const now = performance.now();
    let state: LivePresence["state"] = "listening";
    let wave: number[] | null = null;
    if (this.speaking()) {
      state = "speaking";
      wave = this.waveform();
    } else if (this.waiting && now - this.lastTalkT > 250 && now - this.heardT < 15000) {
      state = "thinking"; // you stopped, it has not answered yet
    } else if (this.endReady) {
      return this.stop(); // the goodbye finished playing
    } else if (this.notes.length && this.session && !this.running.size && now - this.lastTalkT > CALM_MS) {
      this.session.sendRealtimeInput({ text: `(nota da aplicação, não do utilizador) ${this.notes.shift()}` });
      this.waiting = true;
      this.heardT = now;
      this.lastActivity = now;
    }
    this.hooks.onPresence({ state, mood: "green", wave });
    if (now - this.lastActivity > IDLE_MS && !this.speaking()) this.stop("Conversa de voz terminada por inatividade.");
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

  private setStatus(status: LiveStatus, detail?: string, failure?: VoiceFailure): void {
    this.status = status;
    this.hooks.onStatus(status, detail, failure);
  }
}

function describe(err: unknown): string {
  if (err instanceof Error) return `${err.name} ${err.message}`.trim();
  return String(err);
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
