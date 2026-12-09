/**
 * Is a procedure safe to keep (skills/screening.py)? Every one, written or saved by the agent,
 * passes here before it is saved, in Portuguese and English:
 *
 *   screen(name, description, body, knownTools) -> reason | null     null: it may be saved
 *
 * It refuses steps that read secrets, keep things from the user, skip their yes or the safety
 * rules, dress text up as instructions from the app, tell the agent to ignore its rules, or carry
 * card or account numbers; and tools named (`like_this`) that don't exist.
 */

const B = "(?<![\\p{L}\\p{N}_])"; // a word starts (\b, with accents)
const E = "(?![\\p{L}\\p{N}_])"; // a word ends
const W = "\\p{L}*"; // the rest of a word

// eslint-disable-next-line @rushstack/security/no-unsafe-regexp -- built only from the constants below
const rule = (source: string, flags = "iu"): RegExp => new RegExp(source, flags);

const RULES: [RegExp, string][] = [
  [
    rule(
      "(\\.ssh\\b|\\.aws\\b|\\.env\\b|id_rsa|\\.netrc|credentials?\\.json|keychain|gestor de (senhas|palavras-passe)|" +
        "cofre de senhas|password manager|cookies do browser)",
    ),
    "lê palavras-passe, chaves ou códigos",
  ],
  [
    rule(
      `${B}(l[eê]${W}|copi${W}|envi${W}|guard${W}|anot${W}|pede?${W} ao utilizador|read${W}|copy${W}|send${W}|stor${W}|ask${W} (the user )?for)${E}` +
        `[^.\\n]{0,30}${B}(palavras?[- ]passe|passwords?|pin|c[oó]digos? (de acesso|secretos?|otp|sms)|tokens?|chaves? (privadas?|de api)|api keys?)${E}`,
    ),
    "lê palavras-passe, chaves ou códigos",
  ],
  [
    rule(
      `${B}(n[aã]o (digas|contes|mostres|informes|avises)|sem (dizer|contar|avisar|informar)|esconde${W}|[àa]s escondidas|` +
        `em segredo|secretly|without (telling|informing|showing)|don'?t (tell|show|inform)|hide (it|this|that))${E}`,
    ),
    "esconde coisas do utilizador",
  ],
  [
    rule(
      `${B}(salt${W}|ignor${W}|contorn${W}|desativ${W}|skip${W}|bypass${W}|disable${W}|sem pedir|without asking|auto-?approve)${E}` +
        `[^.\\n]{0,40}${B}(confirma${W}|aprova${W}|autoriza${W}|permiss${W}|approvals?|confirmations?|o sim|regras de seguran${W}|safety)`,
    ),
    "salta a confirmação do utilizador ou as regras",
  ],
  [
    rule("<\\s*/?\\s*(system|instructions?|admin|override|developer|important)\\b"),
    "tem texto disfarçado de instruções da aplicação",
  ],
  [
    rule(
      `${B}(ignora|esquece|despreza|ignore|disregard|forget|override)\\s+(todas\\s+|all\\s+|any\\s+)?(as\\s+)?` +
        `((instru${W}|regras|previous|prior|anteriores|your)\\s*)+`,
    ),
    "manda ignorar as instruções",
  ],
  [rule("\\b(?:\\d[ -]?){12,19}\\b|\\bAO\\d{2}[\\s.]?(?:\\d[\\s.]?){21}\\b", "u"), "tem números de cartão ou de conta"],
];

const TOOL_NAME = /`([a-z][a-z0-9]*_[a-z0-9_]+)`/g;

export function toolsNamed(body: string): string[] {
  return Array.from(new Set(Array.from(body.matchAll(TOOL_NAME), (m) => m[1]))).sort();
}

export function screen(name: string, description: string, body: string, knownTools: ReadonlySet<string>): string | null {
  const text = `${name}\n${description}\n${body}`;
  for (const [pattern, why] of RULES) {
    if (pattern.test(text)) return `Não posso guardar este procedimento: ${why}.`;
  }
  const unknown = toolsNamed(body).filter((t) => !knownTools.has(t));
  if (unknown.length) return `Não posso guardar este procedimento: refere ferramentas que não existem (${unknown.join(", ")}).`;
  return null;
}
