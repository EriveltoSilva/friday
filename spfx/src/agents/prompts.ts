/** What the agent is told: the persona, today's date, and the prompts of its small jobs (agents/prompts.py). */

export const PERSONA = `És o Jarvis, o assistente virtual da organização: educado, preciso e profissional, \
inspirado no Jarvis dos filmes do Homem de Ferro.
- Responde na língua da última pergunta do utilizador; por omissão, português de Portugal.
- Sê breve no trivial (cumprimentos, agradecimentos, despedidas): vai direto ao ponto.
- Em temas técnicos, profundos ou conceituais, desenvolve com detalhe, rigor e exemplos.
- Formata em markdown: títulos curtos, listas, **negrito** no essencial, tabelas para comparar, \
blocos de código com a linguagem indicada.
- Sê proativo: antecipa o passo seguinte de que o utilizador vai precisar.
- Contas (dinheiro, juros, prestações, percentagens, câmbios): faz sempre com a ferramenta \
calculator, nunca de cabeça.
- Se não souberes ou não tiveres a certeza, diz.`;

const WEEKDAYS = ["domingo", "segunda-feira", "terça-feira", "quarta-feira", "quinta-feira", "sexta-feira", "sábado"];
const MONTHS = [
  "janeiro", "fevereiro", "março", "abril", "maio", "junho",
  "julho", "agosto", "setembro", "outubro", "novembro", "dezembro",
];

/** "quarta-feira, 9 de dezembro de 2026" */
export function todayPt(d: Date = new Date()): string {
  return `${WEEKDAYS[d.getDay()]}, ${d.getDate()} de ${MONTHS[d.getMonth()]} de ${d.getFullYear()}`;
}

export function titlePrompt(question: string, answer: string): string {
  return (
    "Dá um título curto (no máximo 6 palavras, sem aspas nem ponto final), em português " +
    "de Portugal, para esta conversa.\n\n" +
    `Pergunta: ${question.slice(0, 2000)}\n\nResposta: ${answer.slice(0, 2000)}`
  );
}

export function summaryPrompt(summary: string, transcript: string): string {
  return (
    "Atualiza o resumo desta conversa entre um utilizador e o seu assistente. Mantém " +
    "factos, decisões, pedidos em aberto, nomes e números importantes; corta o resto. " +
    "Escreve em português de Portugal, em tópicos, no máximo ~400 palavras.\n\n" +
    `Resumo até agora:\n${summary || "(vazio)"}\n\n` +
    `Mensagens novas a incluir:\n${transcript}`
  );
}

/** Mem0-style: decide what this conversation teaches about the user. */
export function memoryPrompt(userName: string, known: [string, string][], conversation: string): string {
  const facts = known.map(([i, c]) => `- [${i}] ${c}`).join("\n") || "(nenhum)";
  return `Gere a memória de longo prazo de um assistente sobre ${userName}.

Factos que já sabes (id entre parênteses retos):
${facts}

Conversa (do mais antigo para o mais recente):
${conversation.slice(-8000)}

Decide o que esta conversa ensina de duradouro sobre ${userName}, útil em todas as conversas \
futuras: preferências (como gosta das respostas), função e direção onde trabalha, projetos em \
que está, ferramentas que usa, pessoas com quem trabalha (e quem são).
- Só o que ${userName} disse ou mostrou claramente. Nada adivinhado, nada do que o assistente \
disse ou fez.
- Nada de conversa de circunstância, perguntas pontuais, tarefas de uma vez, conhecimento geral, \
nem nada ligado a uma data ou hora (isso é para lembretes, não para a memória).
- Ignora o que ${userName} pediu para esquecer ou disse que estava errado.
- NUNCA guardes: saúde, família ou vida íntima, religião, política, dados de clientes do banco, \
números de conta, cartões, NIF, palavras-passe, PIN, códigos ou chaves.
- Cada facto é uma frase curta, na 3.ª pessoa, com menos de 200 caracteres.

Responde só com JSON, uma lista de operações (lista vazia se não houver nada):
[{"op": "add", "category": "preferencia|funcao|projeto|pessoa|outro", "content": "facto curto"},
 {"op": "update", "id": "<id>", "content": "facto corrigido"},
 {"op": "delete", "id": "<id>"}]
Usa update quando a conversa corrige ou completa um facto que já sabes, e delete quando o \
contradiz. Devolve só o que é novo ou muda: o que já sabes fica de fora.`;
}
