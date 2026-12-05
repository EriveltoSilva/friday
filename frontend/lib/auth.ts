/**
 * The login session, kept in localStorage (from the wey frontend).
 *
 * The backend's token is a JWT whose claims carry who the user is, so the
 * app shows the name without asking again; the token goes back to the API in
 * `Authorization: Bearer ...` (lib/api.ts).
 */

import { jwtDecode } from "jwt-decode";

interface TokenClaims {
  sub: string;
  username: string;
  full_name: string;
  role: string;
  exp: number; // seconds
}

export interface Session {
  userId: string;
  username: string;
  fullName: string;
  role: string;
  token: string;
  expiresAt: number; // ms
}

const KEY = "session";

export function createSession(token: string): Session {
  const c = jwtDecode<TokenClaims>(token);
  const session: Session = {
    userId: c.sub,
    username: c.username,
    fullName: c.full_name,
    role: c.role,
    token,
    expiresAt: c.exp * 1000,
  };
  localStorage.setItem(KEY, JSON.stringify(session));
  return session;
}

export function getSession(): Session | null {
  try {
    const raw = localStorage.getItem(KEY);
    if (!raw) return null;
    const session = JSON.parse(raw) as Session;
    if (Date.now() >= session.expiresAt) {
      deleteSession();
      return null;
    }
    return session;
  } catch {
    deleteSession();
    return null;
  }
}

export function deleteSession(): void {
  localStorage.removeItem(KEY);
}

/** "Ana Maria Silva" -> "AS" */
export function initials(name: string): string {
  const parts = name.trim().split(/\s+/).filter(Boolean);
  if (!parts.length) return "?";
  return (parts[0][0] + (parts.length > 1 ? parts[parts.length - 1][0] : "")).toUpperCase();
}
