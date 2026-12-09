/**
 * The last error the user saw, to paste in a support request (Definições → "Copiar último
 * erro"): masked, so no key, email or account number leaves with it.
 *
 *   noteError("o SharePoint respondeu 500 a /_api/web/lists");
 *   lastError("BAIO web part") -> "BAIO web part · 2026-12-09T10:00:00Z\no SharePoint respondeu 500…" or ""
 */

let last: { at: string; text: string } | null = null;

const MASKS: [RegExp, string][] = [
  [/\b(sk|pk|key|token)[-_][A-Za-z0-9_-]{8,}/gi, "[chave]"],
  [/Bearer\s+[A-Za-z0-9._-]+/g, "Bearer [token]"],
  [/[\w.+-]+@[\w-]+(\.[\w-]+)+/g, "[email]"],
  [/\b\d[\d -]{8,}\d\b/g, "[número]"], // accounts, cards, IBANs, phones
];

/** Hide what must not leave in a support request. */
export function masked(text: string): string {
  return MASKS.reduce((out, [pattern, replacement]) => out.replace(pattern, replacement), text);
}

export function noteError(text: string): void {
  last = { at: new Date().toISOString(), text: masked(text).slice(0, 2000) };
}

export function lastError(app: string): string {
  return last ? `${app} · ${last.at}\n${last.text}` : "";
}
