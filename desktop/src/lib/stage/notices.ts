/**
 * The notifications on the desktop (a reminder, an agent done, the brief ready, a meeting
 * soon): asked to the backend every half minute; a new one outside the quiet hours
 * ("não incomodar", decided by the server: `silent`) is a toast, and the voice says it at
 * a calm moment when a conversation is on. The first answer only marks what was there.
 */

import { API_BASE } from "./api";

export interface Notice {
  id: string;
  title: string;
  body: string;
  read_at: string | null;
  silent: boolean;
  kind: string;
}

const EVERY_MS = 30_000;

export function watchNotices(onNew: (n: Notice) => void): () => void {
  let seen: Set<string> | null = null;
  const load = async () => {
    try {
      const res = await fetch(`${API_BASE}/notifications`, { cache: "no-store" });
      if (!res.ok) return;
      const found = (await res.json()) as Notice[];
      const fresh = seen ? found.filter((n) => !seen!.has(n.id) && !n.read_at && !n.silent) : [];
      seen = new Set(found.map((n) => n.id));
      fresh.reverse().forEach(onNew); // oldest first
    } catch {
      /* the server is away: next time */
    }
  };
  void load();
  const timer = window.setInterval(() => void load(), EVERY_MS);
  return () => window.clearInterval(timer);
}
