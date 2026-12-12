/**
 * The normal view's paths (the same as the web app's): the pages behind the
 * login, and /login and /criar-conta outside it. Kept apart from the pages
 * (web/routes.tsx) so the router can match a path without importing them.
 */

export type RouteName =
  | "home"
  | "today"
  | "myAgent"
  | "projects"
  | "project"
  | "chat"
  | "memory"
  | "skills"
  | "settings"
  | "admin"
  | "login"
  | "signup";

const PATHS: [string, RouteName][] = [
  ["/", "home"],
  ["/hoje", "today"],
  ["/meu-agente", "myAgent"],
  ["/projetos", "projects"],
  ["/projeto/:id", "project"],
  ["/chat/:id", "chat"],
  ["/memoria", "memory"],
  ["/procedimentos", "skills"],
  ["/definicoes", "settings"],
  ["/admin", "admin"],
  ["/login", "login"],
  ["/criar-conta", "signup"],
];

export interface RouteMatch {
  name: RouteName;
  params: Record<string, string>;
}

function matchPattern(pattern: string, path: string): Record<string, string> | null {
  const want = pattern.split("/");
  const got = path.replace(/\/+$/, "").split("/");
  if (path === "/") got.splice(1, 0, "");
  if (want.length !== got.length) return null;
  const params: Record<string, string> = {};
  for (let i = 0; i < want.length; i++) {
    if (want[i].startsWith(":")) params[want[i].slice(1)] = decodeURIComponent(got[i]);
    else if (want[i] !== got[i]) return null;
  }
  return params;
}

/** "/chat/42" -> {name: "chat", params: {id: "42"}}; null for a path the app doesn't have. */
export function matchRoute(path: string): RouteMatch | null {
  for (const [pattern, name] of PATHS) {
    const params = matchPattern(pattern, path);
    if (params) return { name, params };
  }
  return null;
}
