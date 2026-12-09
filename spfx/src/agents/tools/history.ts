/** search_history: look in what was said before, beyond the summary (agents/tools/history.py). */

import { listChats, recentMessagesOfMine } from "../../chats/repository";
import type { Tool, ToolContext, ToolResult } from "../types";

const MAX_RESULTS = 10;

const fold = (text: string): string =>
  text
    .toLowerCase()
    .normalize("NFD")
    .replace(/[̀-ͯ]/g, "");

async function searchHistory(ctx: ToolContext, args: Record<string, unknown>): Promise<ToolResult> {
  const words = fold(String(args.query ?? "").slice(0, 500))
    .split(/\s+/)
    .filter((w) => w.length > 1);
  if (!words.length) return { error: "diz que palavras procurar" };
  const [messages, chats] = await Promise.all([recentMessagesOfMine(ctx.services), listChats(ctx.services)]);
  const titles = new Map(chats.map((c) => [c.id, c.title]));
  const found = messages.filter((m) => words.every((w) => fold(m.content).includes(w))).slice(0, MAX_RESULTS);
  return {
    results: found.map((m) => ({
      conversation: titles.get(m.chat_id) ?? "",
      this_conversation: m.chat_id === String(ctx.chatId),
      date: (m.created_at ?? "").slice(0, 10),
      who: m.role === "user" ? "utilizador" : "assistente",
      text: m.content.slice(0, 600),
    })),
  };
}

export const HISTORY_TOOLS: Tool[] = [
  {
    name: "search_history",
    description:
      "Procura nas conversas anteriores do utilizador (nesta e nas outras), por palavras. Usa quando o " +
      "resumo não chega ou quando o utilizador fala de algo que disse antes.",
    parameters: {
      type: "object",
      properties: { query: { type: "string", description: "palavras a procurar" } },
      required: ["query"],
    },
    risk: "read",
    run: searchHistory,
    label: (args) => `Procurei no histórico: «${String(args.query ?? "")}»`,
  },
];
