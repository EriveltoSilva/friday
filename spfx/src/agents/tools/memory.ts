/** remember and forget: the user asks the agent to keep or drop a fact (agents/tools/memory.py). */

import { deleteMemory, listMemories, searchMemories } from "../../memories/repository";
import { saveFact } from "../memory";
import type { Tool, ToolContext, ToolResult } from "../types";

const CATEGORIES = ["preferencia", "funcao", "projeto", "pessoa", "outro"];

async function remember(ctx: ToolContext, args: Record<string, unknown>): Promise<ToolResult> {
  // this run already read what others wrote: the fact may come from there, so it waits for review
  const trust = ctx.externalUsed() ? "untrusted" : "auto";
  const memory = await saveFact(ctx.services, String(args.fact ?? ""), String(args.category ?? "outro"), { trust });
  if (!memory) return { error: "não guardei: está vazio ou tem dados sensíveis (números de conta...)" };
  if (memory.trust === "untrusted") {
    return {
      saved: memory.content,
      note: "fica por rever na página Memória: veio depois de ler conteúdo de fora, por isso não o uso até o utilizador confirmar",
    };
  }
  return { saved: memory.content };
}

/** Which fact exactly: that is what the user confirms, and what is then deleted. */
async function prepareForget(ctx: ToolContext, args: Record<string, unknown>): Promise<[Record<string, unknown>, string]> {
  const [memory] = searchMemories(await listMemories(ctx.services), String(args.fact ?? ""), 1);
  if (!memory) return [{ ...args, memory_id: null }, `Esquecer «${String(args.fact ?? "")}» (não encontrei)`];
  return [{ ...args, memory_id: memory.id, content: memory.content }, `Esquecer: «${memory.content}»`];
}

async function forget(ctx: ToolContext, args: Record<string, unknown>): Promise<ToolResult> {
  if (!args.memory_id) return { error: "não encontrei esse facto na memória" };
  try {
    await deleteMemory(ctx.services, String(args.memory_id));
  } catch {
    return { error: "esse facto já não existe" };
  }
  return { forgotten: args.content ?? args.fact };
}

export const MEMORY_TOOLS: Tool[] = [
  {
    name: "remember",
    description:
      "Guarda um facto duradouro sobre o utilizador, quando ele pede para te lembrares (preferências, " +
      "função, projetos, pessoas com quem trabalha). Nunca dados sensíveis.",
    parameters: {
      type: "object",
      properties: {
        fact: { type: "string", description: "o facto, curto, na 3.ª pessoa" },
        category: { type: "string", enum: CATEGORIES, description: "o tipo de facto" },
      },
      required: ["fact"],
    },
    risk: "write",
    run: remember,
    label: (args) => `Guardei na memória: «${String(args.fact ?? "")}»`,
  },
  {
    name: "forget",
    description: "Apaga um facto da memória sobre o utilizador, quando ele pede para esqueceres.",
    parameters: {
      type: "object",
      properties: { fact: { type: "string", description: "o facto a esquecer" } },
      required: ["fact"],
    },
    risk: "irreversible",
    run: forget,
    prepare: prepareForget,
    label: (args) => `Esqueci: «${String(args.fact ?? "")}»`,
  },
];
