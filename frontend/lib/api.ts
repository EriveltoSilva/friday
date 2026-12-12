/**
 * The backend API. The browser only talks to /api/* on this origin; Next
 * proxies it to the backend (next.config.ts), so there is no CORS.
 *
 * Every call carries the session's token. A 401 means the session is over:
 * it is deleted and the user goes back to the login page.
 */

// through the alias, not "./auth": the desktop app puts its own session here (desktop/src/lib/auth.ts)
import { deleteSession, getSession } from "@/lib/auth";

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
  created_at: string;
  updated_at: string;
  pending?: Pending | null; // only from GET /chats/{id}
}

/** A model the composer lists; only `available` ones can be chosen. */
export interface Model {
  id: string;
  name: string;
  description: string;
  available: boolean;
  default: boolean;
}

/** A tool the agent used in an answer (shown as a chip under it). */
export interface ToolUse {
  name: string;
  status: "done" | "error" | "refused";
  label: string;
  show?: ShownFile; // open_file: a file of mine on the server, to show now
}

/** A file of mine on the server (any conversation, project or agent), shown by open_file. */
export interface ShownFile {
  area: string;
  path: string;
  name: string;
  page: boolean;
}

export const shownUrl = (f: ShownFile) => `/me/files?${new URLSearchParams({ area: f.area, path: f.path })}`;

export interface Project {
  id: string;
  name: string;
  description: string;
  instructions: string;
  pinned: boolean;
  created_at: string;
  updated_at: string;
  last_activity: string; // the project or its latest conversation, whichever changed last
}

/** A fact the BAIO knows about the user (GET /me/memories). */
/** The user's own settings (GET/PATCH /me/settings). */
export interface UserSettings {
  voice_mode: "live" | "classic" | "auto"; // classic: local speech, without Google
  voice_name: string; // the Gemini Live voice ("" = the server's)
  wake_word: boolean; // desktop only, off by default
  wake_name: string;
  talk_shortcut: string;
  learn_skills: boolean; // propose procedures learned from answers, for the user to validate
  intro_done: boolean; // the welcome chat was started or skipped
  tour_done: boolean; // the first-run steps were seen or skipped
  delegate: "ask" | "auto"; // background agents only when asked, or also on its own
  crew: Record<string, { model: string | null; effort: "low" | "medium" | "high" | null }>;
  brief: BriefSettings; // the day's brief (O meu dia)
  engine: "auto" | "claude" | "codex" | "none"; // the agent for complex tasks
  engine_where: "auto" | "pc" | "server"; // on my PC (desktop app), the server, or the PC first
  skills_off: string[]; // procedures switched off (slugs): kept, but not used
}

/** One connector of the catalog and my account in it (GET /connectors). */
export interface ConnectorInfo {
  name: string;
  title: string;
  group: string;
  auth: "oauth" | "key" | "password" | "none" | "device";
  sources: string[];
  hint: string;
  fields: string[];
  sensitive: boolean;
  device: boolean; // read on my PC by the desktop app, never on the server
  mac: boolean; // only on a Mac
  available: boolean; // the administrator registered its OAuth app
  account: {
    id: string;
    label: string;
    enabled: boolean;
    last_error: string | null;
    syncs: { source: string; last_sync: string | null; last_error: string | null; items: number; paging: boolean }[];
  } | null;
}

/** The channels outside the app (GET /channels): Teams, Telegram, WhatsApp, email, webhook. */
export interface ChannelsInfo {
  channels: { name: string; title: string; available: boolean; how: string }[];
  identities: { id: string; channel: string; label: string; chat_id: string | null; enabled: boolean; notify: boolean }[];
}

/** An MCP server of mine (GET /connections). */
export interface McpConnection {
  id: string;
  name: string;
  url: string;
  enabled: boolean;
  has_key: boolean;
  tools: { name: string }[];
  last_error: string | null;
}

/** The day's brief: when it is made, what it covers, how it is told (Definições → O meu dia). */
export interface BriefSettings {
  enabled: boolean; // made at `at` on `days`, with a notification
  at: string; // "08:00"
  days: number[]; // Monday 0
  timezone: string; // "" = the server's
  sections: BriefSectionKey[];
  city: string;
  country: string; // the public holidays' (AO, PT, ...)
  interests: string[];
  spoken: boolean;
  call_me: string;
  on_first_chat: boolean; // the day's first conversation starts from it
  on_unlock: boolean; // desktop: told on the first opening or unlocking of the day
  evening: boolean; // the end of the day at evening_at
  evening_at: string;
  alerts: boolean; // during the day: a meeting soon, an important email, an agent done
  quiet_from: string; // "não incomodar": no toasts, no voice (still listed)
  quiet_to: string;
}

export type BriefSectionKey =
  | "attention"
  | "baio"
  | "reminders"
  | "weather"
  | "news"
  | "agenda"
  | "inbox"
  | "tasks"
  | "done"
  | "tomorrow"
  | "first";

/** One fact of the day, with its origin (`id`: kind:ref) and what can be done about it. */
export interface BriefItem {
  id: string;
  title: string;
  when: string;
  who: string;
  detail: string;
  important: boolean;
  action: { kind: string; label: string; target: string } | null;
}

export interface BriefSection {
  key: BriefSectionKey;
  title: string;
  items: BriefItem[];
  error: string; // "não consegui ler o X": the rest goes on
}

/** GET /me/brief: today's (made when there is none, or with ?refresh=true). */
export interface DailyBrief {
  id: string;
  day: string;
  kind: "day" | "evening";
  status: string;
  sections: BriefSection[];
  text: string;
  spoken: string;
  model: string; // "" = put together without a model
  created_at: string;
  updated_at: string;
}

export interface ActivityItem {
  id: string;
  kind: "agent" | "job" | "confirm" | "skill" | "reminder";
  title: string;
  status: string;
  detail: string;
  at: string | null;
  chat_id: string | null;
}

/** GET /me/activity: everything running, or that ran, on the user's behalf. */
export interface Activity {
  running: ActivityItem[];
  waiting: ActivityItem[];
  upcoming: ActivityItem[];
  recent: ActivityItem[];
  errors: ActivityItem[];
}

/** The agents for complex tasks (Claude Code, Codex) and where each can run. */
export interface Engines {
  names: Record<string, string>;
  pc: { online: boolean; name: string | null; engines: string[] };
  server: string[];
  server_enabled: boolean; // false: the administrator turned it off on the server (cloud)
}

/** A background agent (GET /agents): work the BAIO does while the conversation goes on. */
export interface Agent {
  id: string;
  chat_id: string | null;
  parent_id: string | null; // a reviewer: the agent whose work it checks
  kind: string; // scout, builder, writer, reviewer, tidier, operator
  title: string;
  status: "queued" | "running" | "waiting" | "done" | "failed" | "stopped";
  progress: string;
  pending: { tool_call_id: string; label: string } | null; // waiting for the user's yes
  files: { path: string; bytes: number }[];
  steps: number;
  tokens: number;
  error: string | null;
  created_at: string;
  ended_at: string | null;
}

export interface AgentDetail extends Agent {
  brief: string;
  report: string;
  model: string | null;
  effort: string;
  review: boolean;
}

/** Something that happened while the user was away (GET /notifications). */
export interface Notice {
  id: string;
  title: string;
  body: string;
  chat_id: string | null;
  read_at: string | null;
  created_at: string;
  kind: string; // agent | reminder | brief | meeting | email | ...
  silent: boolean; // quiet hours: listed, no toast, no voice
}

/** Work at set times (GET /scheduled-jobs). */
export interface ScheduledJob {
  id: string;
  title: string;
  prompt: string;
  kind: string;
  when: string; // "nos dias úteis às 08:00"
  paused: boolean;
  next_run_at: string | null;
  last_run_at: string | null;
  last_status: string | null;
  last_error: string | null;
}

/** A procedure (skill): how to do something, which the agent follows when a request fits. */
export interface Skill {
  id: string;
  scope: "personal" | "org";
  slug: string;
  name: string;
  description: string; // "Quando…": which requests it fits
  status: "active" | "archived";
  origin: "learned" | "manual" | "promoted" | "installed" | "catalog";
  current_version: number;
  uses: number;
  last_used_at: string | null;
  updated_at: string;
  signed: boolean; // organisation ones: approved and signed (else the agent ignores it)
  proposed: boolean; // proposed to the organisation, waiting for an administrator
}

export interface SkillVersion {
  number: number;
  name: string;
  description: string;
  body: string;
  required_tools: string[];
  max_risk: string;
  source: string | null;
  created_at: string;
}

export interface SkillDetail extends Skill {
  body: string;
  files: string[];
  versions: SkillVersion[];
}

/** Something waiting for a yes: a procedure the agent learned, or one proposed to the organisation. */
export interface SkillProposal {
  id: string;
  kind: "new" | "update" | "org";
  chat_id: string | null;
  message_id: string | null;
  target_skill_id: string | null;
  name: string;
  description: string;
  body: string;
  tools: { name: string; risk: string }[];
  current_body: string | null; // an update: the steps as they are now
  proposed_by: string | null;
  status: string;
  created_at: string;
  expires_at: string;
}

export interface Memory {
  id: string;
  category: "preferencia" | "funcao" | "projeto" | "pessoa" | "outro";
  content: string;
  pinned: boolean;
  learned: boolean; // learned from a conversation (false: written by the user)
  // untrusted: learned after reading an email, a page or a connector, or it reads like an
  // instruction; never used until the user vouches for it ("trusted")
  trust: "trusted" | "auto" | "untrusted";
  created_at: string;
  updated_at: string;
  last_used_at: string | null;
}

export interface UserSummary {
  id: string;
  username: string;
  email: string;
  full_name: string;
  role: "admin" | "user";
  is_active: boolean;
  department: string; // where they work: the Uso tab and the budgets group by it
  created_at: string;
}

/** What the models cost (GET /admin/usage). */
export interface UsageTotals {
  calls: number;
  tokens_in: number;
  tokens_out: number;
  cost: number; // USD
  errors: number;
  first_ms: number | null;
  ms: number | null;
}
export interface UsageRow extends UsageTotals {
  key: string;
  label: string;
  department: string;
  month_cost: number;
  budget: number; // 0: none
  over: "" | "near" | "over";
}
export interface UsageReport {
  days: number;
  total: UsageTotals;
  by_user: UsageRow[];
  by_model: UsageRow[];
  by_day: UsageRow[];
  by_department: UsageRow[];
  warnings: string[];
}

/** GET /admin/quality: how each tool and model does, and the users' 👍/👎. */
export interface ToolStats {
  tool: string;
  calls: number;
  errors: number;
  refused: number;
  cancelled: number;
  asked: number;
  error_rate: number;
  avg_ms: number | null;
}
export interface ModelStats {
  model: string;
  runs: number;
  ok: number;
  errors: number;
  limits: number;
  cancelled: number;
  up: number;
  down: number;
  avg_ms: number | null;
  avg_tokens: number | null;
  first_ms: number | null;
}
export interface QualityStats {
  days: number;
  runs: number;
  rated: number;
  up: number;
  down: number;
  satisfaction: number | null;
  tools: ToolStats[];
  models: ModelStats[];
}
export interface RunSummary {
  id: string;
  user: string;
  chat_id: string;
  model: string;
  status: string;
  outcome: string | null;
  rating: number | null;
  steps: number;
  tokens: number;
  duration_ms: number | null;
  tools: number;
  started_at: string;
}
export interface RunEvent {
  at: string;
  kind: "model" | "tool";
  name: string;
  status: string;
  ms: number | null;
  tokens_in?: number | null;
  tokens_out?: number | null;
  risk?: string | null;
  arguments?: Record<string, unknown> | null;
  error?: string | null;
  confirmed?: boolean | null;
}
export interface RunDetail {
  run: RunSummary;
  error: string | null;
  sealed: boolean;
  events: RunEvent[];
}
export interface AuditCheck {
  ok: boolean;
  entries: number;
  checked: number;
  chain: { seq: number; problem: string }[];
  modified: { kind: string; id: string }[];
  unaudited: { kind: string; id: string }[];
  deleted: number;
  legacy: number; // ended before the audit existed
  at: string;
}

/** A version of the persona and the organisation's rules; id null = the built-in one. */
export interface Persona {
  id: string | null;
  version: number;
  content: string;
  rules: string;
  active: boolean;
  created_at: string | null;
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

/** What POST /chats/{id}/voice gives back: the turn as saved, and the title. */
export interface VoiceSaved {
  messages: Message[];
  title: string;
}

/** What the answer endpoints (messages, retry, confirm) stream back. */
export type AnswerEvent =
  | { type: "delta"; text: string }
  | ({ type: "tool" } & ToolUse)
  | { type: "confirm"; call: { id: string; name: string; label: string } }
  | { type: "done"; message: Message; title: string }
  | { type: "error"; detail: string; code?: string }
  | { type: "switch"; model: string; detail: string }; // a model failed: another one goes on

/** sessionStorage key: a question asked on the start page, for the chat page to send. */
export const PENDING = "pending-question:";

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

/** The backend's error message: FastAPI's {"detail": "..."} or a list of field errors. */
async function errorOf(res: Response): Promise<ApiError> {
  let message = `erro ${res.status}`;
  try {
    const body = await res.json();
    if (typeof body.detail === "string") message = body.detail;
    else if (Array.isArray(body.detail) && body.detail[0]?.msg) {
      const d = body.detail[0];
      message = `${d.loc?.at(-1) ?? "campo"}: ${d.msg}`;
    }
  } catch {
    /* not JSON */
  }
  return new ApiError(res.status, message);
}

async function call(path: string, init: RequestInit = {}): Promise<Response> {
  const session = getSession();
  const headers = new Headers(init.headers);
  if (session) headers.set("Authorization", `Bearer ${session.token}`);
  if (init.body && !headers.has("Content-Type")) headers.set("Content-Type", "application/json");
  const res = await fetch(`/api${path}`, { ...init, headers });
  if (res.status === 401 && session) {
    deleteSession();
    // outside React here: a full page load to the login is the simplest way out
    // eslint-disable-next-line @next/next/no-location-assign-relative-destination
    window.location.assign("/login");
  }
  if (!res.ok) throw await errorOf(res);
  return res;
}

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const res = await call(path, init);
  return (res.status === 204 ? undefined : await res.json()) as T;
}

/** POST and get bytes back (the classic voice's sentences, as WAV). */
export async function postForBytes(path: string, body: unknown, signal?: AbortSignal): Promise<ArrayBuffer> {
  return (await call(path, { method: "POST", body: JSON.stringify(body), signal })).arrayBuffer();
}

/** A text file the backend serves (a page to preview). */
export async function getText(path: string): Promise<string> {
  return (await call(path)).text();
}

/** Download a file the backend serves (with the session, so a plain link won't do). */
export async function download(path: string, filename: string): Promise<void> {
  const blob = await (await call(path)).blob();
  const url = URL.createObjectURL(blob);
  const a = Object.assign(document.createElement("a"), { href: url, download: filename });
  a.click();
  URL.revokeObjectURL(url);
}

export const post = <T>(path: string, body: unknown) =>
  api<T>(path, { method: "POST", body: JSON.stringify(body) });

export const patch = <T>(path: string, body: unknown) =>
  api<T>(path, { method: "PATCH", body: JSON.stringify(body) });

export const remove = (path: string) => api<void>(path, { method: "DELETE" });

/**
 * POST to an answer endpoint and read its server-sent events; `onEvent` gets
 * each one as it arrives (a piece of text, a tool, a confirmation, the end).
 *
 *   /chats/{id}/messages {content}                    ask
 *   /chats/{id}/retry {}                              answer the last question again
 *   /chats/{id}/tool-calls/{call}/confirm {approve}   yes or no to a waiting tool
 */
export async function streamAnswer(
  path: string,
  body: unknown,
  onEvent: (e: AnswerEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  const res = await call(path, { method: "POST", body: JSON.stringify(body), signal });
  const reader = res.body!.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += value;
    let end;
    while ((end = buffer.indexOf("\n\n")) >= 0) {
      const event = buffer.slice(0, end);
      buffer = buffer.slice(end + 2);
      for (const line of event.split("\n")) {
        if (line.startsWith("data: ")) onEvent(JSON.parse(line.slice(6)) as AnswerEvent);
      }
    }
  }
}

/** A Gemini Live voice the user can choose (GET /voice/voices). */
export interface LiveVoice {
  id: string;
  style: string;
  jarvis: boolean; // the voice Eric's Jarvis talks with
}

/** How often a user may run a tool (GET /admin/users/{id}/tool-limits); 0: no limit. */
export interface ToolLimit {
  name: string; // a tool, or "*": every tool without a limit of its own
  per_minute: number;
  per_hour: number;
  source: "user" | "settings"; // this user's own (the admin's), or the defaults (.env)
  shared: boolean; // it follows the limit for every tool
}

export interface ToolLimits {
  every: ToolLimit;
  tools: ToolLimit[];
}
