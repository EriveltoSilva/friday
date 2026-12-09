/**
 * The day's brief (brief/services.py, sources.py, connected.py, evening.py): its sections, each
 * from its own source, already as facts; put in words (compose.ts); kept one per user, day and
 * kind (the BaioBriefs list).
 *
 *   today(services, {kind, refresh})   the stored one, or made now
 *   partial(services, only)            some sections, now, not stored ("e o tempo?")
 *   history(services)                  the days before
 *   briefItem(services, id)            one point in full, from where it came from
 *
 * Sections: agenda, inbox, tasks (Microsoft 365, as the user), attention (actions waiting for
 * the user's yes), reminders, weather. They run side by side, each with a time limit; a source
 * that fails leaves its section saying so and the rest goes on.
 */

import { allWaiting } from "../agents/runs";
import { BRIEF_SECTIONS, type Brief, type BriefItem, type BriefPrefs, type BriefSection, type BriefSummary } from "../api/types";
import { agenda, type DataItem, inbox, item as m365Item, local, short, tasks, NOTE } from "../connectors/m365";
import type { Services } from "../core/context";
import { AppError, badRequest, messageOf, notFound } from "../core/errors";
import { addItem, fromJson, type ItemBase, listItems, noteText, toJson, updateItem } from "../core/items";
import { BRIEFS_LIST } from "../core/lists";
import { getUserSettings } from "../identity/settings";
import { type BriefKind, write } from "./compose";
import { isoDay, on as holidayOn } from "./holidays";
import { listReminders, type Reminder } from "./reminders";
import { forecast } from "./weather";

const TIMEOUT = 15_000; // ms a source may take
const TITLES: Record<string, string> = {
  agenda: "Agenda de hoje",
  attention: "À tua espera",
  inbox: "Email",
  tasks: "Tarefas",
  reminders: "Lembretes",
  weather: "Tempo",
  done: "Feito hoje",
  tomorrow: "Fica para amanhã",
  first: "A primeira coisa de amanhã",
};
const MAX = { agenda: 12, inbox: 8, tasks: 8 };

interface Ctx {
  services: Services;
  prefs: BriefPrefs;
  name: string; // how the brief calls the user
  now: Date;
}

const sameDay = (iso: string | null, day: Date): boolean => !!iso && isoDay(new Date(iso)) === isoDay(day);
const plus = (d: Date, days: number): Date => new Date(d.getFullYear(), d.getMonth(), d.getDate() + days);

function point(fields: Partial<BriefItem> & Pick<BriefItem, "id" | "title">): BriefItem {
  return { when: "", who: "", detail: "", important: false, action: null, ...fields };
}

/** (result, "") or (null, why it failed): one source never stops the others. */
async function timed<T>(work: Promise<T>, what: string): Promise<[T | null, string]> {
  let timer: ReturnType<typeof setTimeout> | undefined;
  const late = new Promise<never>((_resolve, reject) => {
    timer = setTimeout(() => reject(new AppError(504, `não consegui ler ${what} a tempo`)), TIMEOUT);
  });
  try {
    return [await Promise.race([work, late]), ""];
  } catch (e) {
    const why = messageOf(e);
    return [null, why.startsWith("não consegui") ? why : `não consegui ler ${what}: ${why}`];
  } finally {
    clearTimeout(timer);
  }
}

function fromData(i: DataItem, now: Date, when = ""): BriefItem {
  const detail =
    i.kind === "event"
      ? [String(i.meta.location ?? ""), i.people.slice(0, 5).join(", ")].filter(Boolean).join(" · ")
      : i.body.replace(/\s+/g, " ").trim().slice(0, 200);
  return point({
    id: `data:${i.id}`,
    title: i.title,
    when: when || local(i.at, now),
    who: i.kind === "email" ? i.who : "",
    detail,
    important: i.important,
    action: i.url ? { kind: "open_url", label: "Abrir", target: i.url } : null,
  });
}

async function holidays(ctx: Ctx): Promise<BriefItem[]> {
  const out: BriefItem[] = [];
  for (const [offset, said] of [[0, "hoje"], [1, "amanhã"]] as const) {
    const name = await holidayOn(ctx.services.fetch, plus(ctx.now, offset), ctx.prefs.country);
    if (name) out.push(point({ id: `holiday:${offset}`, title: `Feriado: ${name}`, when: said }));
  }
  return out;
}

/** Today's meetings, the unread email (important first) and the tasks due by today. */
async function m365Today(ctx: Ctx): Promise<Record<"agenda" | "inbox" | "tasks", BriefItem[]>> {
  const graph = ctx.services.graph;
  if (!graph) return { agenda: [], inbox: [], tasks: [] };
  const [events, mails, todo] = await Promise.all([agenda(graph, ctx.now), inbox(graph, "unread", 30), tasks(graph)]);
  mails.sort((a, b) => Number(b.important) - Number(a.important));
  const end = plus(ctx.now, 1).getTime();
  const due = todo.filter((t) => !t.at || new Date(t.at).getTime() < end);
  const late = (t: DataItem): boolean => !!t.at && new Date(t.at).getTime() < plus(ctx.now, 0).getTime();
  return {
    agenda: events.map((e) => fromData(e, ctx.now)).slice(0, MAX.agenda),
    inbox: mails.map((m) => fromData(m, ctx.now)).slice(0, MAX.inbox),
    tasks: due.map((t) => fromData(t, ctx.now, late(t) ? "atrasada" : "")).slice(0, MAX.tasks),
  };
}

async function attention(ctx: Ctx): Promise<BriefItem[]> {
  return (await allWaiting(ctx.services)).map((w) =>
    point({
      id: `confirm:${w.chatId}`,
      title: `Espera pelo teu sim: ${w.label}`,
      when: local(w.at, ctx.now),
      important: true,
      action: { kind: "open_chat", label: "Abrir a conversa", target: w.chatId },
    }),
  );
}

function reminderPoint(r: Reminder, now: Date, when?: string): BriefItem {
  return point({
    id: `reminder:${r.id}`,
    title: r.text,
    when: when ?? local(r.due_at, now),
    action: r.chat_id ? { kind: "open_chat", label: "Abrir a conversa", target: r.chat_id } : null,
  });
}

async function weather(ctx: Ctx): Promise<BriefItem[]> {
  if (!ctx.prefs.city) return [];
  const w = await forecast(ctx.services.fetch, ctx.prefs.city, 1);
  const items = [
    point({
      id: "weather:now",
      title: `Agora em ${w.place}: ${w.now.temperature} °C, ${w.now.sky}`,
      detail: w.now.feels_like !== null ? `sensação de ${w.now.feels_like} °C` : "",
    }),
  ];
  const today = w.days[0];
  if (today) {
    items.push(
      point({
        id: "weather:today",
        title: `Hoje: ${today.sky}, de ${today.min} a ${today.max} °C`,
        detail: today.warnings.join("; ") || `chuva: ${today.rain_chance ?? 0}%`,
        important: today.warnings.length > 0,
      }),
    );
  }
  return items;
}

/** The day's sections, in the user's order, only those with something (or an error). */
export async function collect(ctx: Ctx, only?: string[]): Promise<BriefSection[]> {
  const wanted = ctx.prefs.sections.filter((k) => !only?.length || only.includes(k));
  const has = (...keys: string[]): boolean => keys.some((k) => (wanted as string[]).includes(k));
  const [mine, attn, reminders, sky, feriados] = await Promise.all([
    has("agenda", "inbox", "tasks") ? timed(m365Today(ctx), "o teu Microsoft 365") : Promise.resolve([null, ""] as [null, string]),
    has("attention") ? timed(attention(ctx), "o que espera por ti") : Promise.resolve([null, ""] as [null, string]),
    has("reminders") ? timed(listReminders(ctx.services), "os lembretes") : Promise.resolve([null, ""] as [null, string]),
    has("weather") ? timed(weather(ctx), "o tempo") : Promise.resolve([null, ""] as [null, string]),
    has("agenda") ? holidays(ctx) : Promise.resolve([] as BriefItem[]),
  ]);
  const sections: BriefSection[] = [];
  let toldMine = false;
  for (const key of wanted) {
    let items: BriefItem[] = [];
    let error = "";
    if (key === "agenda" || key === "inbox" || key === "tasks") {
      items = mine[0]?.[key] ?? [];
      if (key === "agenda") items = [...feriados, ...items];
      if (!mine[0] && mine[1] && !toldMine) [error, toldMine] = [mine[1], true]; // one source: said once
    } else if (key === "attention") [items, error] = [attn[0] ?? [], attn[1]];
    else if (key === "reminders") {
      items = (reminders[0] ?? []).filter((r) => !r.done_at && sameDay(r.due_at, ctx.now)).map((r) => reminderPoint(r, ctx.now));
      error = reminders[1];
    } else if (key === "weather") [items, error] = [sky[0] ?? [], sky[1]];
    if (items.length || error) sections.push({ key, title: TITLES[key], items, error });
  }
  return sections;
}

/** The end of the day: what got done, what moves to tomorrow, the first thing tomorrow. */
async function collectEvening(ctx: Ctx): Promise<BriefSection[]> {
  const tomorrowDay = plus(ctx.now, 1);
  const graph = ctx.services.graph;
  const [reminders, attn, events, todo] = await Promise.all([
    timed(listReminders(ctx.services), "os lembretes"),
    timed(attention(ctx), "o que espera por ti"),
    graph ? timed(agenda(graph, tomorrowDay), "a agenda de amanhã") : Promise.resolve([[], ""] as [DataItem[], string]),
    graph ? timed(tasks(graph), "as tarefas") : Promise.resolve([[], ""] as [DataItem[], string]),
  ]);
  const all = reminders[0] ?? [];
  const done = all
    .filter((r) => r.done_at && !r.cancelled && sameDay(r.done_at, ctx.now))
    .map((r) => point({ id: `reminder:${r.id}`, title: `Lembrete: ${r.text}`, when: local(r.due_at, ctx.now) }));
  const hhmm = (iso: string | null): string => (iso ? new Date(iso).toLocaleTimeString("pt-PT", { hour: "2-digit", minute: "2-digit" }) : "");
  const tomorrow = [
    ...(events[0] ?? []).map((e) => fromData(e, ctx.now, `amanhã ${hhmm(e.at)}`)),
    ...(todo[0] ?? []).filter((t) => sameDay(t.at, tomorrowDay)).map((t) => fromData(t, ctx.now, "amanhã")),
    ...all.filter((r) => !r.done_at && sameDay(r.due_at, tomorrowDay)).map((r) => reminderPoint(r, ctx.now, `amanhã ${hhmm(r.due_at)}`)),
  ].sort((a, b) => (a.when || "amanhã 99").localeCompare(b.when || "amanhã 99"));
  const later = [...(attn[0] ?? []), ...tomorrow.slice(1)];
  const errors = [reminders[1], attn[1], events[1], todo[1]].filter(Boolean);
  const sections: BriefSection[] = [];
  for (const [key, items] of [["done", done], ["tomorrow", later], ["first", tomorrow.slice(0, 1)]] as const) {
    if (items.length) sections.push({ key, title: TITLES[key], items, error: "" });
  }
  if (errors.length) {
    const last = sections[sections.length - 1];
    if (last) last.error = errors.join("; ");
    else sections.push({ key: "done", title: TITLES.done, items: [], error: errors.join("; ") });
  }
  return sections;
}

// ---------------------------------------------------------------- stored, one per day and kind

interface BriefRow extends ItemBase {
  Title: string; // AAAA-MM-DD
  Kind: string | null;
  Sections: string | null;
  Text: string | null;
  Spoken: string | null;
  Model: string | null;
}

const SELECT = "$select=Id,Created,Modified,Title,Kind,Sections,Text,Spoken,Model";

function toBrief(row: BriefRow): Brief {
  return {
    id: String(row.Id),
    day: row.Title,
    kind: row.Kind === "evening" ? "evening" : "day",
    sections: fromJson<BriefSection[]>(row.Sections, []),
    text: row.Text ?? "",
    spoken: row.Spoken ?? "",
    model: row.Model ?? "",
    updated_at: row.Modified,
  };
}

async function stored(services: Services, day: string, kind: BriefKind): Promise<BriefRow | null> {
  const rows = await listItems<BriefRow>(
    services.sp,
    BRIEFS_LIST,
    `${SELECT}&$filter=AuthorId eq ${services.user.spId} and Title eq '${day}'&$top=5`,
  );
  return rows.find((r) => (r.Kind ?? "day") === kind) ?? null;
}

async function context(services: Services, now = new Date()): Promise<Ctx> {
  const settings = await getUserSettings(services);
  const prefs = settings.brief;
  const name = prefs.call_me.trim() || services.user.name.split(/\s+/)[0] || services.user.name;
  // Microsoft 365 switched off on "O meu agente": the brief doesn't read it
  return { services: settings.m365 ? services : { ...services, graph: null }, prefs, name, now };
}

export async function today(services: Services, options: { kind?: BriefKind; refresh?: boolean; now?: Date } = {}): Promise<Brief> {
  const kind = options.kind ?? "day";
  const ctx = await context(services, options.now);
  const day = isoDay(ctx.now);
  const row = await stored(services, day, kind);
  if (row && !options.refresh) return toBrief(row);
  const sections = kind === "evening" ? await collectEvening(ctx) : await collect(ctx);
  const { text, spoken, model } = await write(services, sections, ctx.name, ctx.now, kind);
  const fields = {
    Title: day,
    Kind: kind,
    Sections: toJson(sections),
    Text: noteText(text),
    Spoken: ctx.prefs.spoken ? noteText(spoken) : "",
    Model: model,
  };
  if (row) {
    await updateItem(services.sp, BRIEFS_LIST, row.Id, fields);
    return toBrief({ ...row, ...fields, Modified: new Date().toISOString() });
  }
  return toBrief(await addItem<BriefRow>(services.sp, BRIEFS_LIST, fields));
}

/** Some sections, now, not stored: "e o tempo?", "o que está à minha espera?". */
export async function partial(services: Services, only: string[]): Promise<BriefSection[]> {
  return collect(await context(services), only.filter((s) => (BRIEF_SECTIONS as readonly string[]).includes(s)));
}

export async function history(services: Services): Promise<BriefSummary[]> {
  const rows = await listItems<BriefRow>(
    services.sp,
    BRIEFS_LIST,
    `${SELECT}&$filter=AuthorId eq ${services.user.spId}&$orderby=Title desc&$top=60`,
  );
  return rows.map((r) => {
    const b = toBrief(r);
    return { day: b.day, kind: b.kind, items: b.sections.reduce((n, s) => n + s.items.length, 0), updated_at: b.updated_at };
  });
}

export async function ofDay(services: Services, day: string, kind: BriefKind = "day"): Promise<Brief> {
  const row = await stored(services, day, kind);
  if (!row) throw notFound("resumo desse dia");
  return toBrief(row);
}

const ITEM_ID = /^(confirm|reminder|weather|holiday|data):(.+)$/;

/** One point of the brief in full, read again from where it came from. */
export async function briefItem(services: Services, id: string): Promise<Record<string, unknown>> {
  const m = ITEM_ID.exec(String(id ?? "").trim());
  if (!m) throw badRequest("id de ponto desconhecido (ex.: data:…, reminder:…, weather:today)");
  const [, kind, ref] = m;
  if (kind === "weather") {
    const prefs = (await getUserSettings(services)).brief;
    return { kind, ...(await forecast(services.fetch, prefs.city, 3)) };
  }
  if (kind === "data") {
    if (!services.graph) throw new AppError(501, "sem acesso ao Microsoft 365 aqui");
    return { ...short(await m365Item(services.graph, ref), 8000), _nota: NOTE };
  }
  if (kind === "reminder") {
    const r = (await listReminders(services)).find((x) => x.id === ref);
    if (!r) throw notFound("lembrete");
    return { kind, text: r.text, due_at: r.due_at, done: !!r.done_at, cancelled: r.cancelled };
  }
  if (kind === "confirm") {
    const w = (await allWaiting(services)).find((x) => x.chatId === ref);
    if (!w) throw notFound("esse ponto já não existe");
    return { kind, waiting_for: w.label, chat_id: w.chatId, how: "o utilizador aprova ou recusa na conversa, no cartão de confirmação" };
  }
  return { kind, note: "um feriado: o nome está no próprio ponto" };
}
