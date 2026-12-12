/**
 * Who is logged in, for the normal view (lib/api.ts, the app shell, the
 * login pages).
 *
 * The token lives in the main process (electron/session.mjs), encrypted, and
 * is added to every /api call there; the page only keeps who is logged in.
 * The login page gets a token from POST /auth/token and calls
 * createSession: it goes to the main process (session:adopt), which checks
 * it and keeps it. In a plain browser (no window.jarvis, for development)
 * the session is kept in localStorage and sent by lib/api.ts.
 */

export interface Session {
  userId: string;
  username: string;
  fullName: string;
  role: string;
  token: string; // "" in the app: the main process adds it
  expiresAt: number; // ms
}

interface Me {
  id?: string;
  sub?: string;
  username?: string;
  full_name?: string | null;
  role?: string;
  exp?: number; // seconds
  offline?: boolean;
}

interface DesktopSession {
  me(): Promise<Me | null>;
  adopt(token: string): Promise<{ ok?: true; me?: Me; error?: string }>;
  logout(): Promise<void>;
}

const desktop = (window as { jarvis?: { session?: DesktopSession } }).jarvis?.session;
const BROWSER_KEY = "session";
const NEVER = Number.MAX_SAFE_INTEGER; // the main process ends it (a 401 logs out)

let current: Session | null = desktop ? null : fromBrowser();
const listeners = new Set<() => void>();

function setCurrent(session: Session | null): void {
  current = session;
  listeners.forEach((listener) => listener());
}

/** The session from who the backend says I am; offline: a saved session, the backend is down. */
function sessionOf(me: Me, token = ""): Session {
  return {
    userId: me.id ?? me.sub ?? "",
    username: me.username ?? "",
    fullName: me.offline ? "Sem ligação ao servidor" : (me.full_name ?? me.username ?? ""),
    role: me.role ?? "user",
    token,
    expiresAt: me.exp ? me.exp * 1000 : NEVER,
  };
}

/** The claims of a JWT, read without checking it (the backend checks it). */
function claimsOf(token: string): Me {
  const part = token.split(".")[1] ?? "";
  const bytes = Uint8Array.from(atob(part.replace(/-/g, "+").replace(/_/g, "/")), (c) => c.charCodeAt(0));
  return JSON.parse(new TextDecoder().decode(bytes)) as Me;
}

function fromBrowser(): Session | null {
  try {
    const session = JSON.parse(localStorage.getItem(BROWSER_KEY) ?? "null") as Session | null;
    return session && Date.now() < session.expiresAt ? session : null;
  } catch {
    return null;
  }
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

/** The session as last set here, for useSyncExternalStore (no side effects while rendering). */
export function sessionSnapshot(): Session | null {
  return current;
}

export function getSession(): Session | null {
  if (current && Date.now() >= current.expiresAt) deleteSession();
  return current;
}

/**
 * After the login page's POST /auth/token. In the app the main process keeps
 * the token, and the app opens once it has (no /api call goes out without it).
 *
 *   createSession(access_token); router.replace("/");
 */
export function createSession(token: string): Session {
  if (!desktop) {
    const session = sessionOf(claimsOf(token), token);
    localStorage.setItem(BROWSER_KEY, JSON.stringify(session));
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
  if (desktop) void desktop.logout();
  else localStorage.removeItem(BROWSER_KEY);
  setCurrent(null);
}

/** "Ana Maria Silva" -> "AS" */
export function initials(name: string): string {
  const parts = name.trim().split(/\s+/).filter(Boolean);
  if (!parts.length) return "?";
  return (parts[0][0] + (parts.length > 1 ? parts[parts.length - 1][0] : "")).toUpperCase();
}
