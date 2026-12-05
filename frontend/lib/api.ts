/**
 * The backend API. The browser only talks to /api/* on this origin; Next
 * proxies it to the backend (next.config.ts), so there is no CORS.
 *
 * Every call carries the session's token. A 401 means the session is over:
 * it is deleted and the user goes back to the login page.
 */

import { deleteSession, getSession } from "./auth";

export interface Chat {
  id: string;
  title: string;
  pinned: boolean;
  created_at: string;
  updated_at: string;
}

/** A model the composer lists; only `available` ones can be chosen (for now, the one in use). */
export interface Model {
  id: string;
  name: string;
  description: string;
  available: boolean;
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
  created_at?: string;
}

/** What POST /chats/{id}/voice gives back: the turn as saved, and the title. */
export interface VoiceSaved {
  messages: Message[];
  title: string;
}

/** What POST /chats/{id}/messages streams back. */
export type AnswerEvent =
  | { type: "delta"; text: string }
  | { type: "done"; message: Message; title: string }
  | { type: "error"; detail: string };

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

export const post = <T>(path: string, body: unknown) =>
  api<T>(path, { method: "POST", body: JSON.stringify(body) });

/** Ask a question in a chat; `onEvent` gets each piece of the answer as it arrives. */
export async function ask(
  chatId: string,
  content: string,
  onEvent: (e: AnswerEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  const res = await call(`/chats/${chatId}/messages`, {
    method: "POST",
    body: JSON.stringify({ content }),
    signal,
  });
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
