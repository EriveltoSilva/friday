/**
 * The web app's session (frontend/lib/auth.ts) as the desktop keeps it.
 * The frontend's `@/lib/auth` resolves here inside the desktop (desktop/src
 * comes before frontend/ in vite.config.ts and tsconfig.json).
 *
 * The token lives in the main process (electron/session.mjs), encrypted, and
 * is added to every /api call there; the page only keeps who is logged in.
 * The frontend's login page gets a token from POST /auth/token and calls
 * createSession: it goes to the main process (session:adopt), which checks
 * it and keeps it. In a plain browser (no window.jarvis) this is the web
 * app's own session, in localStorage.
 */

import * as web from "../../../frontend/lib/auth";
import type { Session } from "../../../frontend/lib/auth";

export { initials, type Session } from "../../../frontend/lib/auth";

interface Me {
  id?: string;
  username?: string;
  full_name?: string | null;
  role?: string;
  offline?: boolean;
}

interface DesktopSession {
  me(): Promise<Me | null>;
  adopt(token: string): Promise<{ ok?: true; me?: Me; error?: string }>;
  logout(): Promise<void>;
}

const desktop = (window as { jarvis?: { session?: DesktopSession } }).jarvis?.session;
const NEVER = Number.MAX_SAFE_INTEGER; // the main process ends it (a 401 logs out)

let current: Session | null = desktop ? null : web.getSession();
const listeners = new Set<() => void>();

function setCurrent(session: Session | null): void {
  current = session;
  listeners.forEach((listener) => listener());
}

/** The session from who the backend says I am; offline: a saved session, the backend is down. */
function sessionOf(me: Me): Session {
  const name = me.offline ? "Sem ligação ao servidor" : (me.full_name ?? me.username ?? "");
  return {
    userId: me.id ?? "",
    username: me.username ?? "",
    fullName: name,
    role: me.role ?? "user",
    token: "", // never here: the main process adds it
    expiresAt: NEVER,
  };
}

/** The claims of a JWT, read without checking it (the main process checks it). */
function claimsOf(token: string): Me {
  const part = token.split(".")[1] ?? "";
  const bytes = Uint8Array.from(atob(part.replace(/-/g, "+").replace(/_/g, "/")), (c) => c.charCodeAt(0));
  const claims = JSON.parse(new TextDecoder().decode(bytes)) as Me & { sub?: string };
  return { ...claims, id: claims.sub };
}

/** Ask the main process who is logged in (once, as the app starts). */
export async function loadSession(): Promise<void> {
  if (!desktop) return;
  const me = await desktop.me().catch(() => null);
  setCurrent(me ? sessionOf(me) : null);
}

/** For useSyncExternalStore: the app shows the login while there is no session. */
export function subscribeSession(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

/** The session as last set here, for useSyncExternalStore (getSession may parse a new copy). */
export function sessionSnapshot(): Session | null {
  return current;
}

export function getSession(): Session | null {
  return desktop ? current : web.getSession();
}

/**
 * After the login page's POST /auth/token: the main process keeps the token;
 * the app opens once it has (so no /api call goes out without it).
 */
export function createSession(token: string): Session {
  if (!desktop) {
    const session = web.createSession(token);
    setCurrent(session);
    return session;
  }
  const session = sessionOf(claimsOf(token));
  desktop.adopt(token).then(
    (r) => (r.ok ? setCurrent(r.me ? sessionOf(r.me) : session) : console.warn("session:", r.error)),
    (err: unknown) => console.warn("session:", err),
  );
  return session;
}

export function deleteSession(): void {
  if (!desktop) web.deleteSession();
  else void desktop.logout();
  setCurrent(null);
}
