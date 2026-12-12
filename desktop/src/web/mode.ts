/**
 * What the window shows: the web app ("web", the normal view) or the stage
 * (the hand-tracked palco). The stage keeps running under the web app, with
 * the camera on, so 🤘 can switch from either side.
 *
 *   const [mode, setMode] = useMode(); setMode("stage");
 */

import { useSyncExternalStore } from "react";

export type ViewMode = "web" | "stage";

let mode: ViewMode = "web";
const listeners = new Set<() => void>();

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

export function setMode(next: ViewMode): void {
  if (next === mode) return;
  mode = next;
  listeners.forEach((listener) => listener());
}

export function toggleMode(): void {
  setMode(mode === "web" ? "stage" : "web");
}

export function useMode(): ViewMode {
  return useSyncExternalStore(subscribe, () => mode);
}
