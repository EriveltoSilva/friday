/**
 * The shapes the screens use: the same as the web app's lib/api.ts, so its components move
 * over as they are. Here they come from the services in the browser, not from HTTP.
 */

import type { ToolUse } from "../agents/types";

export type { ToolUse } from "../agents/types";
export type { ModelChoice as Model } from "../agents/providers";
export type { Memory } from "../memories/repository";

/** An irreversible tool the agent wants to run: it waits for the user's yes or no. */
export interface Pending {
  tool_call_id: string;
  name: string;
  label: string;
  text: string; // what the answer had said before it stopped to ask
}

export interface Chat {
  id: string;
  title: string;
  pinned: boolean;
  project_id: string | null;
  model: string | null; // null: the default model
  kind: "chat" | "intro";
  created_at: string;
  updated_at: string;
  pending?: Pending | null; // only from getChat
}

export interface Source {
  title: string;
  url: string;
}

export interface Message {
  id: string;
  role: "user" | "assistant";
  content: string;
  sources: Source[];
  model?: string | null;
  tokens?: number | null;
  ms?: number | null;
  voice?: boolean; // said in a voice conversation
  tool_calls?: ToolUse[];
  rating?: number | null; // 👍 1, 👎 -1
  created_at?: string;
}

export interface Project {
  id: string;
  name: string;
  description: string;
  instructions: string;
  pinned: boolean;
  created_at: string;
  updated_at: string;
  last_activity: string;
}

/** The parts of the day's brief, in the order the user wants them. */
export const BRIEF_SECTIONS = ["agenda", "attention", "inbox", "tasks", "reminders", "weather"] as const;
export type BriefSectionKey = (typeof BRIEF_SECTIONS)[number];

/** The day's brief: what it covers and how it is told (Hoje → Preferências). */
export interface BriefPrefs {
  sections: BriefSectionKey[];
  city: string; // the weather's ("" = no weather)
  country: string; // the public holidays' (AO)
  call_me: string; // "" = the first name
  spoken: boolean; // also a spoken form, for the voice
}

/** The user's own settings (the BaioUserSettings list). */
export interface UserSettings {
  intro_done: boolean; // the welcome chat was started or skipped
  tour_done: boolean;
  brief: BriefPrefs;
  voice_name: string; // the browser's voice that reads the answers ("" = the first pt-PT one)
  voice_rate: number; // 0.7 to 1.5
  m365: boolean; // the agent and the brief may read my Microsoft 365
  skills_off: string[]; // procedures kept but never followed (slugs)
}

/** What an answer streams back. */
export type AnswerEvent =
  | { type: "delta"; text: string }
  | ({ type: "tool" } & ToolUse)
  | { type: "confirm"; call: { id: string; name: string; label: string } }
  | { type: "done"; message: Message; title: string }
  | { type: "error"; detail: string; code?: string }
  | { type: "switch"; model: string; detail: string };

/** sessionStorage key: a question asked on the start page, for the chat page to send. */
export const PENDING = "baio-pending-question:";

// ---------------------------------------------------------------- the day (brief/)

/** What the user can do about a point of the brief, from its card. */
export interface BriefAction {
  kind: "open_chat" | "open_url";
  label: string;
  target: string; // the chat id, or the address
}

/** One fact of the day, with where it came from (`id`: kind:ref, for brief_item). */
export interface BriefItem {
  id: string;
  title: string;
  when: string; // "09:30", "ontem 18:00"
  who: string;
  detail: string;
  important: boolean;
  action: BriefAction | null;
}

export interface BriefSection {
  key: string;
  title: string;
  items: BriefItem[];
  error: string; // "não consegui ler …": the rest of the brief goes on
}

export interface Brief {
  id: string;
  day: string; // AAAA-MM-DD
  kind: "day" | "evening";
  sections: BriefSection[];
  text: string; // markdown, for the page and the chat
  spoken: string; // for the voice
  model: string; // "" = put together without a model
  updated_at: string;
}

export interface BriefSummary {
  day: string;
  kind: "day" | "evening";
  items: number;
  updated_at: string;
}
