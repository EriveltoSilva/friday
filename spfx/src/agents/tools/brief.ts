/**
 * The day's brief and what comes with it (agents/tools/brief.py), for text and voice alike:
 *
 *   daily_brief(sections?, refresh?, evening?)   "bom dia", "o que tenho hoje?"
 *   brief_item(id)                               one point in full
 *   weather(city?, days?)    holidays(year?, country?)
 *   remind_me(text, at | in_minutes)             cancel_reminder(reminder_id)   my_reminders()
 */

import { ofYear } from "../../brief/holidays";
import { cancelReminder, listReminders, remind } from "../../brief/reminders";
import { briefItem, partial, today } from "../../brief/service";
import { forecast } from "../../brief/weather";
import { BRIEF_SECTIONS, type BriefSection } from "../../api/types";
import { local } from "../../connectors/m365";
import { messageOf } from "../../core/errors";
import { getUserSettings } from "../../identity/settings";
import type { Tool, ToolContext, ToolResult } from "../types";

const obj = (properties: Record<string, unknown>, required: string[] = []): Record<string, unknown> => ({
  type: "object",
  properties,
  required,
});

type Run = (ctx: ToolContext, args: Record<string, unknown>) => Promise<ToolResult>;

/** A tool's failure as the model reads it: never thrown. */
const safely =
  (run: Run): Run =>
  async (ctx, args) => {
    try {
      return await run(ctx, args);
    } catch (e) {
      return { error: messageOf(e) };
    }
  };

function items(sections: BriefSection[]): Record<string, unknown>[] {
  return sections.map((s) => ({
    section: s.title,
    ...(s.error ? { error: s.error } : {}),
    items: s.items.map(({ action: _action, ...i }) => Object.fromEntries(Object.entries(i).filter(([, v]) => v !== "" && v !== false))),
  }));
}

async function dailyBrief(ctx: ToolContext, args: Record<string, unknown>): Promise<ToolResult> {
  const only = (Array.isArray(args.sections) ? args.sections : []).map(String).filter((s) => (BRIEF_SECTIONS as readonly string[]).includes(s));
  const evening = !!args.evening;
  if (only.length && !evening) return { sections: items(await partial(ctx.services, only)) };
  const brief = await today(ctx.services, { kind: evening ? "evening" : "day", refresh: !!args.refresh });
  return {
    day: brief.day,
    kind: brief.kind,
    made_at: brief.updated_at,
    sections: items(brief.sections),
    ...(ctx.channel === "voice" && brief.spoken ? { spoken: brief.spoken } : { text: brief.text }),
    _como: "conta-o com as tuas palavras, curto; para um ponto em detalhe usa brief_item(id)",
  };
}

async function weather(ctx: ToolContext, args: Record<string, unknown>): Promise<ToolResult> {
  const city = String(args.city ?? "").trim() || (await getUserSettings(ctx.services)).brief.city;
  return { ...(await forecast(ctx.services.fetch, city, Number(args.days) || 1)) };
}

async function holidays(ctx: ToolContext, args: Record<string, unknown>): Promise<ToolResult> {
  const country = String(args.country ?? "").trim().toUpperCase() || (await getUserSettings(ctx.services)).brief.country;
  const year = Number(args.year) || new Date().getFullYear();
  return { country, year, holidays: await ofYear(ctx.services.fetch, year, country) };
}

/** "AAAA-MM-DD HH:MM" in the user's local time, or in so many minutes. */
export function whenOf(args: Record<string, unknown>, now = new Date()): Date | null {
  if (args.in_minutes !== undefined && args.in_minutes !== null && args.in_minutes !== "") {
    const minutes = Math.round(Number(args.in_minutes));
    if (!(minutes >= 1 && minutes <= 525_600)) return null;
    return new Date(now.getTime() + minutes * 60_000);
  }
  const m = /^(\d{4})-(\d{2})-(\d{2})[ T](\d{1,2}):(\d{2})/.exec(String(args.at ?? "").trim());
  if (!m) return null;
  const [, y, mo, d, h, mi] = m.map(Number);
  return new Date(y, mo - 1, d, h, mi);
}

async function remindMe(ctx: ToolContext, args: Record<string, unknown>): Promise<ToolResult> {
  const due = whenOf(args);
  if (!due) return { error: "diz quando: at (AAAA-MM-DD HH:MM) ou in_minutes" };
  const r = await remind(ctx.services, String(args.text ?? ""), due, ctx.chatId === null ? null : String(ctx.chatId));
  return { reminder_id: r.id, text: r.text, when: local(r.due_at), note: "avisa nesta página enquanto estiver aberta" };
}

async function myReminders(ctx: ToolContext): Promise<ToolResult> {
  const open = (await listReminders(ctx.services)).filter((r) => !r.done_at);
  return { reminders: open.map((r) => ({ reminder_id: r.id, text: r.text, when: local(r.due_at) })) };
}

async function cancel(ctx: ToolContext, args: Record<string, unknown>): Promise<ToolResult> {
  const r = await cancelReminder(ctx.services, String(args.reminder_id ?? ""));
  return { cancelled: r.text };
}

export const BRIEF_TOOLS: Tool[] = [
  {
    name: "daily_brief",
    external: true,
    description:
      "O resumo do dia do utilizador: a agenda, o email por ler, as tarefas, o que espera pelo sim dele, os " +
      "lembretes e o tempo. Usa quando ele diz «briefing», «bom dia», «o que tenho hoje?», «resumo do dia». " +
      "Pedir outra vez no mesmo dia dá o mesmo (refresh=true faz de novo). Para só uma parte («e o tempo?», " +
      "«o que está à minha espera?»), passa sections. Cada ponto tem um id para brief_item. Ao fim do dia " +
      "(«fecho do dia», «o que fica para amanhã?»), evening=true.",
    parameters: obj({
      sections: { type: "array", items: { type: "string", enum: [...BRIEF_SECTIONS] }, description: "só estas secções (agora, sem guardar)" },
      refresh: { type: "boolean", description: "fazer de novo (atualiza)" },
      evening: { type: "boolean", description: "o fecho do dia: feito hoje, fica para amanhã, a primeira coisa" },
    }),
    risk: "read",
    run: safely(dailyBrief),
    label: (args) => (args.evening ? "Preparei o fecho do dia" : "Preparei o resumo do dia"),
  },
  {
    name: "brief_item",
    external: true,
    description:
      "Um ponto do resumo do dia em detalhe, lido de novo da origem: um email, uma reunião, uma tarefa, um " +
      "lembrete, o que uma confirmação espera, a previsão do tempo. Usa quando o utilizador pergunta por um ponto.",
    parameters: obj({ id: { type: "string", description: "o id do ponto (ex.: data:mail:…, weather:today)" } }, ["id"]),
    risk: "read",
    run: safely((ctx, args) => briefItem(ctx.services, String(args.id ?? ""))),
    label: () => "Vi um ponto do resumo em detalhe",
  },
  {
    name: "weather",
    description: "O tempo agora e a previsão (até 7 dias), com avisos de chuva, calor, UV e vento. Sem cidade, usa a do utilizador.",
    parameters: obj({
      city: { type: "string", description: "a cidade (ex.: Luanda, Benguela)" },
      days: { type: "integer", description: "dias de previsão, 1 a 7" },
    }),
    risk: "read",
    run: safely(weather),
    label: (args) => `Vi o tempo${args.city ? ` em ${String(args.city)}` : ""}`,
  },
  {
    name: "holidays",
    description: "Os feriados de um ano (por omissão este) e de um país (código de 2 letras; por omissão o do utilizador, Angola).",
    parameters: obj({ year: { type: "integer" }, country: { type: "string" } }),
    risk: "read",
    run: safely(holidays),
    label: (args) => `Vi os feriados${args.country ? ` de ${String(args.country)}` : ""}`,
  },
  {
    name: "remind_me",
    description:
      "Um lembrete simples a uma hora: avisa nesta página do BAIO (enquanto estiver aberta). Dá at (hora local do " +
      "utilizador, AAAA-MM-DD HH:MM) ou in_minutes.",
    parameters: obj(
      {
        text: { type: "string", description: "de que lembrar" },
        at: { type: "string", description: "AAAA-MM-DD HH:MM" },
        in_minutes: { type: "integer", description: "daqui a quantos minutos" },
      },
      ["text"],
    ),
    risk: "write",
    run: safely(remindMe),
    label: (args) => `Lembrete: «${String(args.text ?? "").slice(0, 80)}»`,
  },
  {
    name: "my_reminders",
    description: "Os lembretes que ainda não avisaram, com o id de cada um (para cancel_reminder).",
    parameters: obj({}),
    risk: "read",
    run: safely(myReminders),
    label: () => "Vi os teus lembretes",
  },
  {
    name: "cancel_reminder",
    description: "Cancela um lembrete que ainda não avisou (o id vem de my_reminders).",
    parameters: obj({ reminder_id: { type: "string" } }, ["reminder_id"]),
    risk: "write",
    run: safely(cancel),
    label: () => "Cancelei um lembrete",
  },
];
