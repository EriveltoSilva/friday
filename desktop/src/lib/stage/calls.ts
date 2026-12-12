/**
 * The desktop's voice conversations, kept like the web's: the first turn creates a
 * conversation in the history, every turn after it is saved there, and when the call
 * ends the backend learns from it what is worth remembering (POST /chats/{id}/voice/end).
 * The session (the Authorization header) is added by the Electron main process.
 */

import type { ClassicEvent, ClassicHooks } from "@/lib/common/voice/classic.ts";
import { API_BASE } from "./api";

async function postJson<T>(path: string, body: unknown): Promise<T> {
  const res = await fetch(API_BASE + path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!res.ok) {
    const data = await res.json().catch(() => null);
    throw new Error(data?.detail ?? `HTTP ${res.status}`);
  }
  return (await res.json()) as T;
}

/** A one-use Gemini Live token for the stage (its tools are carried out here). */
export const stageToken = () => postJson<{ token: string; model: string; slow?: string[] }>("/voice/token", {});

export class VoiceHistory {
  chatId: string | null = null;
  // the last answer saved, for its 👍/👎 (the admin's Qualidade tab counts them)
  lastAnswer: string | null = null;
  onAnswer: (id: string | null) => void = () => {};
  // the conversation's model: "pc:<name>" when the user chose this PC's Ollama (Definições)
  model: string | null = null;
  private startedAt = "";
  private queue: Promise<void> = Promise.resolve(); // turns are saved one at a time, in order

  /** What a new conversation is created with. */
  body(): { model?: string } {
    return this.model ? { model: this.model } : {};
  }

  /** A call starts: its turns go into a new conversation. */
  begin(): void {
    this.chatId = null;
    this.answered(null);
    this.startedAt = new Date().toISOString();
  }

  turn(user: string, assistant: string): void {
    this.queue = this.queue
      .then(async () => {
        if (!this.chatId) this.chatId = (await postJson<{ id: string }>("/chats", this.body())).id;
        const saved = await postJson<{ messages?: { id: string; role: string }[] }>(`/chats/${this.chatId}/voice`, {
          user,
          assistant,
        });
        const answer = saved.messages?.filter((m) => m.role === "assistant").at(-1);
        if (answer) this.answered(answer.id);
      })
      .catch((err) => console.warn("voz: não guardei a volta", err));
  }

  answered(id: string | null): void {
    this.lastAnswer = id;
    this.onAnswer(id);
  }

  /** 👍 (1), 👎 (-1) or taken back (0) on the last answer. */
  async rate(rating: number): Promise<void> {
    if (!this.chatId || !this.lastAnswer) return;
    await postJson(`/chats/${this.chatId}/messages/${this.lastAnswer}/rating`, { rating });
  }

  /** The call ended: once every turn is saved, the memory pass over them. */
  end(): void {
    const startedAt = this.startedAt;
    this.queue = this.queue.then(async () => {
      if (!this.chatId) return;
      await postJson(`/chats/${this.chatId}/voice/end`, { started_at: startedAt }).catch(() => {});
    });
  }
}

/** The user's voice mode (Definições): "classic" uses ClassicVoice, the rest Gemini Live. */
export async function voiceMode(): Promise<string> {
  try {
    const res = await fetch(`${API_BASE}/me/settings`, { cache: "no-store" });
    return res.ok ? ((await res.json()) as { voice_mode: string }).voice_mode : "auto";
  } catch {
    return "auto";
  }
}

/**
 * The classic voice's halves on the desktop: our server first (Whisper, Piper), this PC
 * when the server doesn't answer (the local models, once downloaded), and the system's
 * voice as the last resort. The questions go to the text agent, in the call's conversation.
 */
export function classicHooks(calls: VoiceHistory): Pick<ClassicHooks, "transcribe" | "speak" | "ask"> {
  const local = window.jarvis?.voice;
  return {
    transcribe: async (wav, signal) => {
      try {
        const res = await fetch(`${API_BASE}/voice/transcribe`, {
          method: "POST",
          headers: { "Content-Type": "audio/wav" },
          body: wav,
          signal,
        });
        if (res.ok) return ((await res.json()) as { text: string }).text;
        if (res.status < 500) throw new Error((await res.json().catch(() => null))?.detail ?? `HTTP ${res.status}`);
      } catch (err) {
        if (!local || (err instanceof Error && !/fetch|network|HTTP 5/i.test(err.message))) throw err;
      }
      if (!local) throw new Error("o servidor não respondeu e a voz local não está disponível");
      const heard = await local.transcribe(await wav.arrayBuffer());
      if (heard.error) throw new Error(heard.error);
      return heard.text ?? "";
    },
    speak: async (text, signal) => {
      try {
        const res = await fetch(`${API_BASE}/voice/speak`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ text }),
          signal,
        });
        if (res.ok) return await res.arrayBuffer();
      } catch {
        // the server is away: this PC
      }
      const said = await local?.speak(text);
      return said?.wav ? (said.wav.buffer.slice(said.wav.byteOffset, said.wav.byteOffset + said.wav.byteLength) as ArrayBuffer) : null;
    },
    ask: async (text, onEvent) => {
      if (!calls.chatId) calls.chatId = (await postJson<{ id: string }>("/chats", calls.body())).id;
      await streamEvents(`/chats/${calls.chatId}/messages`, { content: text }, onEvent, (id) => calls.answered(id));
    },
  };
}

/** POST to an answer endpoint and hand on the events the voice cares about. */
async function streamEvents(
  path: string,
  body: unknown,
  onEvent: (e: ClassicEvent) => void,
  onSaved: (messageId: string) => void = () => {},
): Promise<void> {
  const res = await fetch(API_BASE + path, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!res.ok || !res.body) throw new Error((await res.json().catch(() => null))?.detail ?? `HTTP ${res.status}`);
  const reader = res.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += value;
    let end;
    while ((end = buffer.indexOf("\n\n")) >= 0) {
      const line = buffer.slice(0, end).split("\n").find((l) => l.startsWith("data: "));
      buffer = buffer.slice(end + 2);
      if (!line) continue;
      const e = JSON.parse(line.slice(6));
      if (e.type === "delta") onEvent({ type: "delta", text: e.text });
      else if (e.type === "confirm") onEvent({ type: "confirm", label: e.call.label });
      else if (e.type === "error") onEvent({ type: "error", detail: e.detail });
      else if (e.type === "done" && e.message?.id) onSaved(e.message.id);
    }
  }
}
