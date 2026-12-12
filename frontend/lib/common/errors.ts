/**
 * The last error the user saw, kept (masked) so Definições can copy it for support:
 * "Copiar último erro". Same masking idea as the backend's core/redact.py: keys,
 * tokens, emails and long numbers never leave in it.
 */

const KEY = "baio:last-error";

export function redact(text: string): string {
  return text
    .replace(/\bBearer\s+[\w.~+/=-]+/gi, "Bearer [apagado]")
    .replace(/\beyJ[\w-]+\.[\w-]+\.[\w-]+/g, "[token]")
    .replace(/\b(?:sk|AIza|ghp|xox[bp])[\w-]{12,}/g, "[chave]")
    .replace(/([?&](?:token|key|api_key|password)=)[^&\s]+/gi, "$1[apagado]")
    .replace(/[\w.+-]+@[\w-]+(?:\.[\w-]+)+/g, "[email]")
    .replace(/\d[\d\s-]{7,}\d/g, "[número]");
}

/** Keep `text` as the last error (where: what the user was doing). */
export function rememberError(text: string, where = ""): void {
  try {
    const at = new Date().toISOString();
    localStorage.setItem(KEY, JSON.stringify({ at, where, text: redact(text).slice(0, 2000) }));
  } catch {
    // no storage (private mode): nothing to copy later
  }
}

/** The last error as text to paste, or "" when there is none. */
export function lastError(app = "BAIO"): string {
  try {
    const e = JSON.parse(localStorage.getItem(KEY) ?? "null") as { at: string; where: string; text: string } | null;
    if (!e) return "";
    return `${app} · ${e.at}${e.where ? ` · ${e.where}` : ""}\n${e.text}`;
  } catch {
    return "";
  }
}
