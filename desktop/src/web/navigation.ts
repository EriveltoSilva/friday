/**
 * `next/navigation` for the web app inside the desktop (vite.config.ts aliases
 * it here). The frontend's components run as they are; only the router is
 * ours: the History API on the app's own origin (app://jarvis/ or Vite), so
 * a reload (Ctrl+R) keeps the page. Routes: web/route-paths.ts
 * (the paths) and web/routes.tsx (their pages).
 *
 *   const router = useRouter(); router.push("/chat/123");
 */

import { useMemo, useSyncExternalStore } from "react";

import { matchRoute } from "./route-paths";

const listeners = new Set<() => void>();

/** The page's path; the built app opens at /index.html, which is the start page. */
function currentPath(): string {
  const path = window.location.pathname;
  return path === "/index.html" ? "/" : path;
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

function notify(): void {
  listeners.forEach((listener) => listener());
}

window.addEventListener("popstate", notify);

/** Go to `href` on this origin (push: a new history entry; replace: this one). */
export function navigate(href: string, replace = false): void {
  const url = new URL(href, window.location.href);
  if (url.origin !== window.location.origin) {
    window.open(url.href, "_blank"); // electron/main.mjs opens it in the browser
    return;
  }
  if (url.href === window.location.href) return;
  if (replace) window.history.replaceState(null, "", url.href);
  else window.history.pushState(null, "", url.href);
  notify();
}

export function usePathname(): string {
  return useSyncExternalStore(subscribe, currentPath);
}

export function useSearchParams(): URLSearchParams {
  const search = useSyncExternalStore(subscribe, () => window.location.search);
  return useMemo(() => new URLSearchParams(search), [search]);
}

export function useParams<T extends Record<string, string>>(): T {
  return (matchRoute(usePathname())?.params ?? {}) as T;
}

export interface AppRouter {
  push(href: string): void;
  replace(href: string): void;
  back(): void;
  forward(): void;
  refresh(): void;
  prefetch(href: string): void;
}

const router: AppRouter = {
  push: (href) => navigate(href),
  replace: (href) => navigate(href, true),
  back: () => window.history.back(),
  forward: () => window.history.forward(),
  refresh: notify,
  prefetch: () => {},
};

export function useRouter(): AppRouter {
  return router;
}
