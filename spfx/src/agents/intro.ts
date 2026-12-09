/**
 * The welcome chat: four questions that start the BAIO's memory of a new user (agents/intro.py).
 *
 * A fixed opener (saved as the first answer), two questions that grow out of the answers,
 * then a fixed last one. No tools in this chat. When it ends, one memory pass over the whole
 * chat keeps what it learned (agents/memory.ts).
 */

export const QUESTIONS = 4;
export const INTRO_TITLE = "Conhecer-te";

export function opener(firstName: string, me = "BAIO"): string {
  return (
    `Olá ${firstName}, sou o ${me}! Estou aqui para te ajudar no dia a dia. Para começar a ` +
    "conhecer-te, tenho quatro perguntas rápidas. Em que estás a trabalhar por estes dias?"
  );
}

function rules(name: string): string {
  return (
    `Esta é uma conversa curta e descontraída para conheceres ${name}, que começou agora a ` +
    "usar-te. Sê curioso e simpático, não um entrevistador. Queres a forma geral dos dias " +
    `de ${name}: o que faz, a direção onde trabalha, os projetos e as ferramentas que usa ` +
    "(pelo nome) e UM objetivo real, nas suas palavras. Nunca perguntes pela vida pessoal, " +
    "pela família ou pelo nome. Sem ferramentas nesta conversa. Sem listas.\n" +
    "SALTAR: se quiser parar ou saltar (quaisquer palavras), deixa: UMA frase curta e " +
    "simpática, sem pergunta, e mais nada.\n" +
    "PEDIDOS: se em vez de responder pedir que faças algo, não o faças agora: diz em poucas " +
    "palavras que é um bom pedido para logo a seguir a estas perguntas, e repete a pergunta."
  );
}

/** The note that goes with answer `n` (1-based). */
export function introNote(n: number, name: string): string {
  const head = "\n\n## Conversa de boas-vindas (nota da aplicação, não do utilizador)\n";
  const left = QUESTIONS - n;
  const react =
    "Reage ao que disse MESMO, em poucas palavras concretas que provem que ouviste, depois " +
    "faz UMA pergunta fácil que nasce daí e cobre terreno novo. No máximo três frases curtas.";
  if (left >= 2) return `${head}${rules(name)}\nEsta foi a resposta ${n} de ${QUESTIONS}. ${react}`;
  if (left === 1) {
    return (
      `${head}${rules(name)}\nEsta foi a resposta ${n} de ${QUESTIONS}. Reage em poucas ` +
      "palavras e faz a última pergunta, dita como a última ('última:'): como gosta que lhe " +
      "respondas (curto e direto, ou com detalhe e exemplos)? Duas frases curtas no máximo."
    );
  }
  return (
    `${head}Esta foi a ÚLTIMA resposta. Não perguntes mais nada. Despede-te da conversa com ` +
    `simpatia: reage ao que disse, agradece a ${name} por te contar sobre si e diz numa frase ` +
    "por onde podem começar, com as palavras dele. Três frases curtas, sem pergunta."
  );
}

const SKIP = /^\s*(salta\w*|saltar|para\b|parar|chega|agora n[aã]o|depois|skip|stop|cancel\w*)[\s.!]*$/i;

export function wantsSkip(text: string): boolean {
  return SKIP.test(text || "");
}
