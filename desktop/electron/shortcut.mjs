// The global talk shortcut (Definições: talk_shortcut, "ctrl+alt" by default): held down
// anywhere in Windows, the BAIO listens; let go, it answers. A tap starts hands-free.
// Electron's globalShortcut only knows "pressed", not "let go", so this listens to the
// keyboard with uiohook-napi (loaded only when used: it is native code).
//
//   combo("ctrl+alt") -> { down(key), up(key) } -> "down" | "up" | null
import { createRequire } from "node:module";

const require = createRequire(import.meta.url);

// a name in the shortcut -> the uiohook key names that count as it (left or right)
const SIDES = {
  ctrl: ["Ctrl", "CtrlRight"],
  alt: ["Alt", "AltRight"],
  shift: ["Shift", "ShiftRight"],
  win: ["Meta", "MetaRight"],
  meta: ["Meta", "MetaRight"],
  space: ["Space"],
};
const keysOf = (part) => SIDES[part] ?? [part.length === 1 ? part.toUpperCase() : part[0].toUpperCase() + part.slice(1)];

/** Tracks which keys are down; says when the whole shortcut goes down, and when it breaks. */
export function combo(shortcut) {
  const groups = String(shortcut || "ctrl+alt")
    .toLowerCase()
    .split("+")
    .filter(Boolean)
    .map(keysOf);
  const held = new Set();
  let active = false;
  const complete = () => groups.every((g) => g.some((k) => held.has(k)));
  return {
    down(key) {
      held.add(key);
      if (!active && complete()) {
        active = true;
        return "down";
      }
      return null;
    },
    up(key) {
      held.delete(key);
      if (active && !complete()) {
        active = false;
        return "up";
      }
      return null;
    },
  };
}

let hook = null; // { uIOhook, names }
let current = null;

/** Listen for `shortcut`; `send("down" | "up")`. Returns why it can't, or "". */
export function listen(shortcut, send) {
  if (!hook) {
    try {
      const { uIOhook, UiohookKey } = require("uiohook-napi");
      const names = new Map(Object.entries(UiohookKey).map(([name, code]) => [code, name]));
      hook = { uIOhook, names };
      uIOhook.on("keydown", (e) => {
        const r = current?.down(names.get(e.keycode));
        if (r) current.send(r);
      });
      uIOhook.on("keyup", (e) => {
        const r = current?.up(names.get(e.keycode));
        if (r) current.send(r);
      });
      uIOhook.start();
    } catch (e) {
      return `o atalho global não está disponível (${e.message})`;
    }
  }
  current = Object.assign(combo(shortcut), { send });
  return "";
}

export function stopListening() {
  current = null;
  hook?.uIOhook.stop();
  hook = null;
}
