/**
 * The voice's part of the agent (agents/voice.py): how an answer to a spoken question is
 * written, and the user's spoken yes or no to an action waiting for it.
 *
 * A spoken question goes to the same agent as a typed one (same tools, limits and
 * confirmations); the answer is read out loud, so the model is told to speak, not to write.
 * The yes can only come from the user: `decision` reads what the browser HEARD them say,
 * never what the model says. "Sim", "eu aprovo", "confirmo" run it; "não", "eu nego",
 * "cancela" refuse it; anything else, or both, leaves it waiting and the voice asks again.
 */

const YES =
  /(?<![\p{L}\p{N}])(sim|claro|confirm\p{L}*|aprov\p{L}*|autoriz\p{L}*|pode\p{L}*|avan[çc]\p{L}*|for[çc]a|faz|fa[çc]a|ok|okay|est[áa] bem|yes|go ahead)(?![\p{L}\p{N}])/iu;
const NO =
  /(?<![\p{L}\p{N}])(n[ãa]o|nao|neg\p{L}*|recus\p{L}*|rejeit\p{L}*|cancel\p{L}*|espera|pára|nunca|stop)(?![\p{L}\p{N}])/iu;

/** True (a yes), false (a no), or null (not clear: ask again). */
export function decision(heard: string): boolean | null {
  const yes = YES.test(heard ?? "");
  const no = NO.test(heard ?? "");
  return yes !== no ? yes : null;
}

/** Added to the system prompt when the question was spoken: the answer will be heard. */
export const VOICE_NOTE = `

## Como falas (esta pergunta foi dita; a resposta vai ser lida em voz alta)
- Frases curtas, uma ideia de cada vez; nada de markdown, listas, tabelas, links ou código.
- Números, datas e nomes escritos como se dizem em voz alta.
- O reconhecimento de fala engana-se: se a pergunta não faz sentido, pergunta o que ele quis dizer; não inventes.
- Uma ação que precisa do sim do utilizador é pedida pelo sistema; não lhe perguntes tu nem respondas por ele.`;

/** What the voice says when an action waits for the user's yes. */
export function askToConfirm(label: string): string {
  return `Preciso do teu sim para isto: ${label}. Dizes «aprovo» ou «nego»?`;
}

export const ASK_AGAIN = "Não percebi. Aprovas ou negas?";
