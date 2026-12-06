/**
 * The stage's voice: one place for the ways to talk to the BAIO on the desktop.
 *
 *   - Gemini Live (LiveVoice) or the classic voice (ClassicVoice: our server, or this PC
 *     offline), per the user's voice mode in Definições
 *   - the conversation saved in the history (VoiceHistory)
 *   - the wake phrase, when turned on (WakeListener, paused while talking)
 *   - the global talk shortcut (electron/shortcut.mjs): hold to talk, tap for hands-free
 */

import { ClassicVoice } from "@shared/voice/classic.ts";
import { rememberError } from "@shared/errors.ts";
import type { LiveStatus, VoiceFailure } from "@shared/voice/live.ts";
import { API_BASE, type Presence } from "./api";
import { VoiceHistory, classicHooks, stageToken } from "./calls";
import { connectGemini, LiveVoice } from "./live";
import { WakeListener } from "./wake";

const TAP_MS = 250; // shorter: a tap (hands-free); longer: hold to talk

export interface UserSettings {
  voice_mode: "live" | "classic" | "auto";
  voice_name: string; // the Gemini Live voice ("" = the server's)
  wake_word: boolean;
  wake_name: string;
  talk_shortcut: string;
  learn_skills: boolean;
  intro_done: boolean;
  pc_folders: string[];
}

export interface TalkHooks {
  onPresence: (p: Presence | null) => void;
  onCaption: (who: "user" | "assistant", text: string) => void;
  onStatus: (status: LiveStatus, detail?: string) => void;
  onWakeListening: (on: boolean) => void;
  runTool: (name: string, args: Record<string, unknown>) => Promise<unknown>;
}

/** What the main process offers the stage for talking (preload.cjs). */
interface DesktopTalk {
  configure(c: { shortcut: string; wake: boolean; listening: boolean; name: string }): Promise<void>;
  onKey(fn: (down: boolean) => void): () => void;
  onOpenSettings(fn: () => void): () => void;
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

  constructor(hooks: TalkHooks) {
    this.hooks = hooks;
    const shown = {
      onPresence: hooks.onPresence,
      onCaption: hooks.onCaption,
      onStatus: (status: LiveStatus, detail?: string, failure?: VoiceFailure) => {
        if (status === "connecting") {
          this.calls.begin();
          this.wake.pause();
        }
        if (status === "off") {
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
      onTool: (name, args) => hooks.runTool(name, args),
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
    if (talk) this.unlisten.push(talk.onKey((down) => (down ? this.press() : this.release())));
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
    this.current = this.settings?.voice_mode === "classic" ? this.classic : this.live;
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

  stop(): void {
    this.live.stop();
    this.classic.stop();
    this.wake.stop();
    this.unlisten.forEach((u) => u());
  }
}
