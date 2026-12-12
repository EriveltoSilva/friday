/**
 * The wake phrase: a greeting right before the BAIO's name ("olá BAIO", "ei, BAIO"),
 * at the start of what was said. The name alone never wakes it (it comes up when
 * people talk about the BAIO), and neither does a greeting in the middle of a sentence.
 *
 *   wakeFrom("Olá BAIO, abre o relatório", "BAIO") -> { rest: "abre o relatório" }
 *   wakeFrom("o BAIO é ótimo", "BAIO")             -> null
 *
 * Speech to text mishears names, so a few letters may differ, more for longer names
 * (allowedEdits); the first letter must match and the length be close. The name may
 * also come out split in two words ("bai o"). `cleanWakeName` checks a name the user
 * types before it is saved.
 */

export const DEFAULT_WAKE_NAME = "BAIO";

const GREETINGS = new Set(["olá", "ola", "oi", "ei", "eí", "hei", "hey", "ey", "eh", "hi", "alô", "alo"]);
// words heard all the time, and other assistants' names: they would wake it by mistake
const COMMON = new Set([
  "olá", "obrigado", "obrigada", "então", "pronto", "certo", "agora", "depois", "sempre", "nunca", "isto",
  "isso", "aquilo", "pessoal", "malta", "senhor", "senhora", "doutor", "doutora", "chefe", "amigo", "amiga",
  "hello", "there", "okay", "yeah", "thanks", "sorry", "right", "listen", "everyone",
  "siri", "alexa", "google", "cortana", "copilot", "gemini", "chatgpt", "claude", "jarvis",
]);

/** A typed name -> { name } to save, or { why } it can't be (in words for the user). */
export function cleanWakeName(raw: string): { name: string } | { why: string } {
  const t = raw.trim().replace(/^(olá|ola|ei|hey|oi)[\s,]+/i, "");
  if (!t) return { name: DEFAULT_WAKE_NAME };
  if (/\s/.test(t)) return { why: "Só uma palavra, por favor." };
  if (!/^\p{L}+$/u.test(t)) return { why: "Só letras, por favor." };
  if (t.length < 4) return { why: "Pelo menos 4 letras, para não ser ouvido por engano." };
  if (t.length > 20) return { why: "No máximo 20 letras." };
  if (COMMON.has(t.toLowerCase())) return { why: `«${t}» ouve-se muito no dia a dia (ou acorda outro assistente).` };
  return { name: t.toUpperCase() === t ? t : t[0].toUpperCase() + t.slice(1).toLowerCase() };
}

interface Word {
  text: string; // lower case, without accents' variants of apostrophes
  start: number;
  end: number;
}

function words(text: string): Word[] {
  return [...text.matchAll(/[\p{L}\p{N}]+/gu)].map((m) => ({
    text: m[0].toLowerCase(),
    start: m.index!,
    end: m.index! + m[0].length,
  }));
}

/** Letters to change, add or remove to turn `a` into `b`. */
export function edits(a: string, b: string): number {
  const x = [...a];
  const y = [...b];
  let prev = Array.from({ length: y.length + 1 }, (_, j) => j);
  for (let i = 1; i <= x.length; i++) {
    const cur = [i];
    for (let j = 1; j <= y.length; j++) {
      cur[j] = Math.min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (x[i - 1] === y[j - 1] ? 0 : 1));
    }
    prev = cur;
  }
  return prev[y.length];
}

/** How many letters may differ: more for a longer name. */
export function allowedEdits(name: string): number {
  const n = [...name].length;
  return n >= 8 ? 2 : n >= 4 ? 1 : 0; // names have 4 letters at least
}

// how speech to text mishears Portuguese: b/v and i/y sound alike ("olá vai" for "olá BAIO")
const fold = (s: string) =>
  s
    .normalize("NFD")
    .replace(/\p{M}/gu, "")
    .toLowerCase()
    .replace(/v/g, "b")
    .replace(/y/g, "i");

/** The wake phrase in `text`, and what was said after it; null when it isn't there. */
export function wakeFrom(text: string, name: string = DEFAULT_WAKE_NAME): { rest: string } | null {
  const target = fold(name);
  const ws = words(text);
  for (let i = 0; i + 1 < ws.length && i <= 2; i++) {
    if (!GREETINGS.has(ws[i].text)) continue;
    // only spaces or a comma between the greeting and the name
    if (!/^[\s,]*$/.test(text.slice(ws[i].end, ws[i + 1].start))) continue;
    const candidates: [string, number, number][] = [[ws[i + 1].text, ws[i + 1].end, allowedEdits(target)]];
    if (i + 2 < ws.length) candidates.push([ws[i + 1].text + ws[i + 2].text, ws[i + 2].end, allowedEdits(target) - 1]);
    // the closest reading wins ("bai o": "baio" over "bai")
    let best: { end: number; d: number } | null = null;
    for (const [heard, end, allowed] of candidates) {
      const h = fold(heard);
      const close = h[0] === target[0] && Math.abs(h.length - target.length) <= 1;
      const d = edits(h, target);
      if (close && d <= Math.max(0, allowed) && (!best || d < best.d)) best = { end, d };
    }
    if (best) return { rest: text.slice(best.end).replace(/^[^\p{L}\p{N}]+/u, "").trim() };
  }
  return null;
}
