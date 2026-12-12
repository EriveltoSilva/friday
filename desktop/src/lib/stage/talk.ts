/**
 * The stage's voice: one place for the ways to talk to the BAIO on the desktop.
 *
 *   - Gemini Live (LiveVoice) or the classic voice (ClassicVoice: our server, or this PC
 *     offline), per the user's voice mode in Definições
 *   - the conversation saved in the history (VoiceHistory)
 *   - the wake phrase, when turned on (WakeListener, paused while talking)
 *   - the global talk shortcut (electron/shortcut.mjs): hold to talk, tap for hands-free
 *   - the same tools as the text agent: the stage's own run here (StageEngine.runTool),
 *     every other one on the server (POST /voice/tools), checked and recorded like text
 *   - the day: the brief's card while it is told (onBrief); told on the first opening or
 *     unlocking of the PC each day when the user asks for it (Definições → O meu dia)
 *   - open_file: a file of the user's on the server (a page from a past conversation) is
 *     shown on the stage (onShow)
 *   - an action that needs the user's yes waits (onApproval: the stage shows the question
 *     in a circle, Aprovo / Nego); saying "eu aprovo" / "eu nego" works too: what THIS app
 *     heard goes with confirm_action, never what the model says
 */

import { ClassicVoice } from "@/lib/common/voice/classic.ts";
import { rememberError } from "@/lib/common/errors.ts";
import type { LiveStatus, VoiceFailure } from "@/lib/common/voice/live.ts";
import { API_BASE, type Presence } from "./api";
import { VoiceHistory, classicHooks, stageToken } from "./calls";
import { connectGemini, LiveVoice } from "./live";
import { WakeListener } from "./wake";

const DAY_TOLD = "baio:day-told"; // the day the brief was told on opening the PC
const TAP_MS = 250; // shorter: a tap (hands-free); longer: hold to talk
// carried out here, by the stage (backend/src/voice/tools.py); the rest go to the server
const STAGE_TOOLS = new Set([
  "open_path", "list_folder", "read_file", "show_card", "clear_screen", "press_keys", "type_text", "desktop_mode",
]);

/** A file of the user's on the server to show on the stage (open_file). */
export interface Shown {
  area: string;
  path: string;
  name: string;
  page: boolean;
}

/** An action waiting for the user's yes. */
export interface Approval {
  id: string;
  what: string;
}

type ToolResult = {
  needs_confirmation?: boolean;
  confirm_id?: string;
  what?: string;
  error?: string;
  show?: Shown;
  show_brief?: "day" | "evening";
};

/** The day's brief settings the desktop uses (the rest are edited on the web). */
export interface BriefPrefs {
  enabled: boolean;
  at: string;
  city: string;
  on_unlock: boolean;
  evening: boolean;
  evening_at: string;
  alerts: boolean;
  quiet_from: string;
  quiet_to: string;
  [key: string]: unknown;
}

export interface UserSettings {
  voice_mode: "live" | "classic" | "auto";
  voice_name: string; // the Gemini Live voice ("" = the server's)
  wake_word: boolean;
  wake_name: string;
  talk_shortcut: string;
  learn_skills: boolean;
  intro_done: boolean;
  pc_folders: string[];
  brief?: BriefPrefs;
  skills_off?: string[]; // procedures switched off (slugs)
  local_model?: string; // this PC's Ollama model for the conversations ("" = the server's)
}

export interface TalkHooks {
  onPresence: (p: Presence | null) => void;
  onCaption: (who: "user" | "assistant", text: string) => void;
  onStatus: (status: LiveStatus, detail?: string) => void;
  onWakeListening: (on: boolean) => void;
  runTool: (name: string, args: Record<string, unknown>) => Promise<unknown>;
  onApproval: (approval: Approval | null) => void;
  onShow: (file: Shown) => void;
  onBrief: (kind: "day" | "evening") => void;
  onAnswer?: (id: string | null) => void; // the last answer saved: 👍/👎 on the stage
}

/** What the main process offers the stage for talking (preload.cjs). */
interface DesktopTalk {
  configure(c: { shortcut: string; wake: boolean; listening: boolean; name: string }): Promise<void>;
  onKey(fn: (down: boolean) => void): () => void;
  onOpenSettings(fn: () => void): () => void;
  onDay(fn: () => void): () => void;
}
const desktopTalk = (): DesktopTalk | undefined => (window as { jarvis?: { talk?: DesktopTalk } }).jarvis?.talk;

export async function loadSettings(): Promise<UserSettings | null> {
  try {
    const res = await fetch(`${API_BASE}/me/settings`, { cache: "no-store" });
    return res.ok ? ((await res.json()) as UserSettings) : null;
  } catch {
    return null;
  }
}

/** The Gemini Live voices the user can choose (jarvis: the one Eric's Jarvis talks with). */
export async function loadVoices(): Promise<{ id: string; style: string; jarvis: boolean }[]> {
  try {
    const res = await fetch(`${API_BASE}/voice/voices`, { cache: "no-store" });
    return res.ok ? await res.json() : [];
  } catch {
    return [];
  }
}

export async function saveSettings(patch: Partial<UserSettings>): Promise<UserSettings> {
  const res = await fetch(`${API_BASE}/me/settings`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(patch),
  });
  const body = await res.json().catch(() => null);
  if (!res.ok) throw new Error(typeof body?.detail === "string" ? body.detail : "não consegui guardar");
  return body as UserSettings;
}

export class Talk {
  settings: UserSettings | null = null;
  private readonly hooks: TalkHooks;
  private calls = new VoiceHistory();
  private live: LiveVoice;
  private classic: ClassicVoice;
  private current: LiveVoice | ClassicVoice | null = null;
  private wake: WakeListener;
  private pressedAt = 0;
  private wasOn = false; // a conversation was on when the shortcut went down
  private unlisten: (() => void)[] = [];
  private heard = ""; // what the user said last (our transcription, for confirmations)
  approval: Approval | null = null;

  constructor(hooks: TalkHooks) {
    this.hooks = hooks;
    this.calls.onAnswer = (id) => hooks.onAnswer?.(id);
    const shown = {
      onPresence: hooks.onPresence,
      onCaption: (who: "user" | "assistant", text: string) => {
        if (who === "user") this.heard = text;
        hooks.onCaption(who, text);
      },
      onStatus: (status: LiveStatus, detail?: string, failure?: VoiceFailure) => {
        if (status === "connecting") {
          this.calls.begin();
          this.wake.pause();
        }
        if (status === "off") {
          this.setApproval(null); // it expires on the server too
          this.calls.end();
          if (detail && failure) rememberError(`${detail} (${failure})`, "voz no desktop");
          if (this.settings?.wake_word) this.wake.resume();
        }
        hooks.onStatus(status, detail);
      },
    };
    this.live = new LiveVoice({
      ...shown,
      getToken: stageToken,
      connect: connectGemini,
      onTurn: (user, assistant) => this.calls.turn(user, assistant),
      onTool: (name, args, signal) =>
        STAGE_TOOLS.has(name) ? hooks.runTool(name, args) : this.serverTool(name, args, signal),
    });
    // the classic voice's turns are saved by the text agent itself (it is the one answering)
    this.classic = new ClassicVoice({ ...shown, ...classicHooks(this.calls) });
    this.wake = new WakeListener({
      transcribe: async (wav) => {
        const heard = await window.jarvis?.voice?.transcribe(wav);
        if (!heard || heard.error) throw new Error(heard?.error ?? "sem voz local");
        return heard.text ?? "";
      },
      onWake: (rest) => void this.start(rest.split(/\s+/).length >= 2 ? rest : ""),
      onListening: (on) => {
        hooks.onWakeListening(on);
        void this.configureDesktop();
      },
    });
    const talk = desktopTalk();
    if (talk) {
      this.unlisten.push(talk.onKey((down) => (down ? this.press() : this.release())));
      this.unlisten.push(talk.onDay(() => void this.dayStarts()));
    }
  }

  /** The PC opened or was unlocked: the first time each day, the brief (if asked). */
  async dayStarts(): Promise<void> {
    if (!this.settings) this.settings = await loadSettings();
    const today = new Date().toLocaleDateString("sv"); // YYYY-MM-DD, local
    if (!this.settings?.brief?.on_unlock || localStorage.getItem(DAY_TOLD) === today) return;
    localStorage.setItem(DAY_TOLD, today);
    this.hooks.onBrief("day");
    if (this.status === "off") void this.start("O meu dia: faz-me o resumo do dia.");
  }

  get status(): LiveStatus {
    return this.current?.status ?? "off";
  }

  /** Something to say at a calm moment of the conversation (a background agent's news). */
  note(text: string): void {
    if (this.current === this.live && this.live.status === "on") this.live.note(text);
  }

  /** The user's settings (loaded, or just saved): the wake phrase and the shortcut follow them. */
  async apply(settings?: UserSettings | null): Promise<void> {
    this.settings = settings ?? (await loadSettings());
    const s = this.settings;
    const local = await window.jarvis?.voice?.status().catch(() => null);
    if (s?.wake_word && local?.ready) this.wake.start(s.wake_name);
    else this.wake.stop();
    await this.configureDesktop();
  }

  /** Why the wake phrase can't listen now ("" when it can). */
  async wakeBlocked(): Promise<string> {
    if (!window.jarvis?.voice) return "só na app de desktop";
    const local = await window.jarvis.voice.status().catch(() => null);
    return local?.ready ? "" : "transfere primeiro a voz local";
  }

  private async configureDesktop(): Promise<void> {
    await desktopTalk()
      ?.configure({
        shortcut: this.settings?.talk_shortcut ?? "ctrl+alt",
        wake: !!this.settings?.wake_word,
        listening: this.wake.listening,
        name: this.settings?.wake_name ?? "BAIO",
      })
      .catch(() => {});
  }

  toggle(): void {
    if (this.status !== "off") return this.current!.stop();
    void this.start();
  }

  /** Start a conversation (in the user's voice mode); `first` is asked right away. */
  async start(first = ""): Promise<void> {
    if (this.status !== "off") return;
    if (!this.settings) this.settings = await loadSettings();
    // the local model answers through the text agent: the classic voice (Live is Gemini's)
    this.calls.model = this.settings?.local_model ? `pc:${this.settings.local_model}` : null;
    const classic = this.settings?.voice_mode === "classic" || !!this.settings?.local_model;
    this.current = classic ? this.classic : this.live;
    await this.current.start();
    if (first) this.ask(first, first);
  }

  /** Ask something in words, as if it had been said. */
  ask(prompt: string, caption: string): void {
    if (this.current === this.classic) void this.classic.askText(prompt, caption);
    else this.live.ask(prompt, caption);
  }

  /** The squeezed card: Live (it has show_card), or the classic voice when that one is on. */
  summarize(prompt: string, caption: string): void {
    if (this.status === "off") {
      this.current = this.live;
      void this.live.start();
    }
    this.ask(prompt, caption);
  }

  private press(): void {
    this.pressedAt = performance.now();
    this.wasOn = this.status !== "off";
    if (!this.wasOn) void this.start();
  }

  /** A tap starts hands-free (or ends the conversation); a hold ends after the answer. */
  private release(): void {
    if (!this.current || this.status === "off") return;
    const tap = performance.now() - this.pressedAt < TAP_MS;
    if (tap && this.wasOn) this.current.stop();
    else if (!tap && !this.wasOn) this.current.finishAfterAnswer();
  }

  private setApproval(approval: Approval | null): void {
    this.approval = approval;
    this.hooks.onApproval(approval);
  }

  /** A tool of the text agent, run by the server for this conversation. */
  private async serverTool(name: string, args: Record<string, unknown>, signal?: AbortSignal): Promise<unknown> {
    const heard = name === "confirm_action" ? this.heard : "";
    const res = await fetch(`${API_BASE}/voice/tools`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name, args, chat_id: this.calls.chatId, heard }),
      signal,
    });
    const body = await res.json().catch(() => null);
    if (!res.ok) return { error: typeof body?.detail === "string" ? body.detail : `HTTP ${res.status}` };
    const result = body.result as ToolResult;
    if (result.show) this.hooks.onShow(result.show);
    if (result.show_brief) this.hooks.onBrief(result.show_brief);
    if (result.needs_confirmation && result.confirm_id) this.setApproval({ id: result.confirm_id, what: result.what ?? "" });
    else if (name === "confirm_action" && !result.error?.includes("pergunta outra vez")) this.setApproval(null);
    return result;
  }

  /** Aprovo / Nego pressed on the stage: the click is the answer; the model hears how it went. */
  /** 👍/👎 on the last answer (1, -1, or 0 to take it back). */
  rate(rating: number): Promise<void> {
    return this.calls.rate(rating);
  }

  async answer(approve: boolean): Promise<void> {
    const approval = this.approval;
    if (!approval) return;
    this.setApproval(null);
    const said = approve ? "Aprovo" : "Nego";
    try {
      const res = await fetch(`${API_BASE}/voice/confirm/${approval.id}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ approve, chat_id: this.calls.chatId }),
      });
      const body = await res.json().catch(() => null);
      this.note(`O utilizador carregou em «${said}» no ecrã para «${approval.what}». Resultado: ${JSON.stringify(body?.result ?? body).slice(0, 800)}`);
    } catch {
      this.note(`O utilizador carregou em «${said}», mas a resposta não chegou ao servidor: pergunta-lhe outra vez.`);
    }
  }

  stop(): void {
    this.live.stop();
    this.classic.stop();
    this.wake.stop();
    this.unlisten.forEach((u) => u());
  }
}
