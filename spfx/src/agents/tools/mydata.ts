/**
 * The user's own Microsoft 365, as the user (agents/tools/mydata.py): mail, calendar, To Do and
 * files. Reading is free; the three actions always ask for the user's yes, and that yes can't be
 * skipped (Tool.alwaysAsk).
 *
 *   search_my_data(query, source?, since?, person?)   my_agenda(day?)   my_inbox(filter?)
 *   my_tasks()   my_item(id)   draft_reply(id, text)   accept_meeting(id, response?, comment?)
 *   complete_task(id)
 */

import {
  agenda,
  answerMeeting,
  completeTask,
  draftReply,
  type InboxFilter,
  inbox,
  item,
  NOTE,
  search,
  short,
  tasks,
} from "../../connectors/m365";
import { AppError, messageOf } from "../../core/errors";
import type { Graph } from "../../core/graph";
import { isoDay } from "../../brief/holidays";
import type { Tool, ToolContext, ToolResult } from "../types";

const obj = (properties: Record<string, unknown>, required: string[] = []): Record<string, unknown> => ({
  type: "object",
  properties,
  required,
});

const ID = { id: { type: "string", description: "o id, de search_my_data / my_inbox / my_agenda / my_tasks" } };

/** With Graph, and the failure said to the model instead of thrown. */
const withGraph =
  (run: (graph: Graph, args: Record<string, unknown>, ctx: ToolContext) => Promise<ToolResult>): Tool["run"] =>
  async (ctx, args) => {
    try {
      if (!ctx.services.graph) throw new AppError(501, "sem acesso ao Microsoft 365 aqui");
      return await run(ctx.services.graph, args, ctx);
    } catch (e) {
      return { error: messageOf(e) };
    }
  };

/** "hoje", "amanhã", "ontem" or AAAA-MM-DD -> a local day. */
export function dayOf(text: string, now = new Date()): Date {
  const words: Record<string, number> = { hoje: 0, amanhã: 1, amanha: 1, ontem: -1, "depois de amanhã": 2 };
  const t = String(text || "hoje").trim().toLowerCase();
  if (t in words) return new Date(now.getFullYear(), now.getMonth(), now.getDate() + words[t]);
  const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(t);
  return m ? new Date(Number(m[1]), Number(m[2]) - 1, Number(m[3])) : new Date(now.getFullYear(), now.getMonth(), now.getDate());
}

/** What exactly will change, for the confirmation card. */
async function describe(ctx: ToolContext, args: Record<string, unknown>, what: string): Promise<[Record<string, unknown>, string]> {
  try {
    const found = ctx.services.graph ? await item(ctx.services.graph, String(args.id ?? "")) : null;
    return [args, found ? `${what} «${found.title.slice(0, 80)}»` : what];
  } catch {
    return [args, what];
  }
}

export const MYDATA_TOOLS: Tool[] = [
  {
    name: "search_my_data",
    external: true,
    description:
      "Pesquisa no Microsoft 365 do utilizador (email, reuniões, ficheiros, tarefas): «o que disse a Ana sobre o " +
      "orçamento?», «o contrato do cliente X». source: mail, calendar, files, tasks (vazio: mail, calendar e " +
      "files). since: AAAA-MM-DD (email). person: um nome ou email (email).",
    parameters: obj(
      { query: { type: "string" }, source: { type: "string" }, since: { type: "string" }, person: { type: "string" } },
      ["query"],
    ),
    risk: "read",
    run: withGraph(async (graph, args) => {
      const found = await search(graph, String(args.query ?? ""), {
        source: String(args.source ?? ""),
        since: String(args.since ?? ""),
        person: String(args.person ?? ""),
      });
      return { results: found.map((i) => short(i, 300)), _nota: NOTE };
    }),
    label: (args) => `A procurar «${String(args.query ?? "")}» no teu Microsoft 365`,
  },
  {
    name: "my_agenda",
    external: true,
    description: "As reuniões de um dia (hoje, amanhã ou AAAA-MM-DD), com horas, local e quem vem.",
    parameters: obj({ day: { type: "string" } }),
    risk: "read",
    run: withGraph(async (graph, args) => {
      const day = dayOf(String(args.day ?? ""));
      return { day: isoDay(day), meetings: (await agenda(graph, day)).map((e) => short(e, 200)), _nota: NOTE };
    }),
    label: (args) => `A ver a agenda de ${String(args.day || "hoje")}`,
  },
  {
    name: "my_inbox",
    external: true,
    description: "Os emails mais recentes da caixa de entrada. filter: unread (por omissão), important ou all.",
    parameters: obj({ filter: { type: "string", enum: ["unread", "important", "all"] } }),
    risk: "read",
    run: withGraph(async (graph, args) => {
      const filter = (["unread", "important", "all"].includes(String(args.filter)) ? args.filter : "unread") as InboxFilter;
      return { filter, emails: (await inbox(graph, filter)).map((m) => short(m, 200)), _nota: NOTE };
    }),
    label: () => "A ver o teu email",
  },
  {
    name: "my_tasks",
    external: true,
    description: "As tarefas por fazer do Microsoft To Do, as que vencem primeiro.",
    parameters: obj({}),
    risk: "read",
    run: withGraph(async (graph) => ({ tasks: (await tasks(graph)).map((t) => short(t, 160)), _nota: NOTE })),
    label: () => "A ver as tuas tarefas",
  },
  {
    name: "my_item",
    external: true,
    description: "Um email, reunião, tarefa ou ficheiro inteiro, pelo id.",
    parameters: obj(ID, ["id"]),
    risk: "read",
    run: withGraph(async (graph, args) => ({ ...short(await item(graph, String(args.id ?? "")), 8000), _nota: NOTE })),
    label: () => "A abrir um item do teu Microsoft 365",
  },
  {
    name: "draft_reply",
    description:
      "Escreve uma resposta a um email e deixa-a nos rascunhos do Outlook (não envia): o utilizador revê e envia. " +
      "Pede sempre o sim dele.",
    parameters: obj({ ...ID, text: { type: "string", description: "o texto da resposta" } }, ["id", "text"]),
    risk: "write",
    alwaysAsk: true,
    maxArgs: 20_000,
    run: withGraph(async (graph, args) => {
      if (!String(args.text ?? "").trim()) return { error: "diz o texto da resposta" };
      return draftReply(graph, String(args.id ?? ""), String(args.text));
    }),
    prepare: (ctx, args) => describe(ctx, args, "Deixar nos rascunhos uma resposta a"),
    label: () => "Deixar uma resposta nos rascunhos",
  },
  {
    name: "accept_meeting",
    description: "Responde a um convite: accept (por omissão), tentative ou decline. Pede o sim.",
    parameters: obj(
      { ...ID, response: { type: "string", enum: ["accept", "tentative", "decline"] }, comment: { type: "string" } },
      ["id"],
    ),
    risk: "write",
    alwaysAsk: true,
    run: withGraph((graph, args) => answerMeeting(graph, String(args.id ?? ""), String(args.response || "accept"), String(args.comment ?? ""))),
    prepare: (ctx, args) =>
      describe(ctx, args, ({ tentative: "Responder «talvez» a", decline: "Recusar" } as Record<string, string>)[String(args.response)] ?? "Aceitar"),
    label: (args) => ({ decline: "Recusar a reunião", tentative: "Responder «talvez»" } as Record<string, string>)[String(args.response)] ?? "Aceitar a reunião",
  },
  {
    name: "complete_task",
    description: "Marca uma tarefa do To Do como feita. Pede o sim.",
    parameters: obj(ID, ["id"]),
    risk: "write",
    alwaysAsk: true,
    run: withGraph((graph, args) => completeTask(graph, String(args.id ?? ""))),
    prepare: (ctx, args) => describe(ctx, args, "Marcar como feita"),
    label: () => "Marcar a tarefa como feita",
  },
];
