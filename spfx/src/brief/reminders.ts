/**
 * Reminders: a note at a time (the BaioReminders list; brief/services.py's remind). While the
 * page is open, the app tells the ones that came due (app/hooks/use-reminders.ts); with the page
 * closed nobody is told here (a Power Automate flow on the list can do it later).
 *
 *   remind(services, text, due, chatId)   cancelReminder(services, id)
 *   listReminders(services)               mine, open first then the newest
 *   dueReminders(services, now)           open and due: to tell now (then markTold)
 */

import type { Services } from "../core/context";
import { badRequest, notFound } from "../core/errors";
import { addItem, getItem, type ItemBase, listItems, updateItem } from "../core/items";
import { REMINDERS_LIST } from "../core/lists";

export const MAX_REMINDERS = 50; // open at once

export interface Reminder {
  id: string;
  text: string;
  due_at: string;
  done_at: string | null;
  cancelled: boolean;
  chat_id: string | null;
}

interface ReminderRow extends ItemBase {
  Title: string | null;
  DueAt: string;
  DoneAt: string | null;
  Cancelled: boolean | null;
  ChatId: number | null;
  AuthorId: number;
}

const SELECT = "$select=Id,Created,Modified,Title,DueAt,DoneAt,Cancelled,ChatId,AuthorId";

function toReminder(row: ReminderRow): Reminder {
  return {
    id: String(row.Id),
    text: row.Title ?? "",
    due_at: row.DueAt,
    done_at: row.DoneAt ?? null,
    cancelled: !!row.Cancelled,
    chat_id: row.ChatId ? String(row.ChatId) : null,
  };
}

export async function listReminders(services: Services): Promise<Reminder[]> {
  const rows = await listItems<ReminderRow>(
    services.sp,
    REMINDERS_LIST,
    `${SELECT}&$filter=AuthorId eq ${services.user.spId}&$orderby=DueAt desc&$top=500`,
  );
  const all = rows.map(toReminder);
  const open = all.filter((r) => !r.done_at).sort((a, b) => a.due_at.localeCompare(b.due_at));
  return [...open, ...all.filter((r) => r.done_at)];
}

export async function remind(services: Services, text: string, due: Date, chatId: string | null = null): Promise<Reminder> {
  const clean = text.split(/\s+/).join(" ").trim().slice(0, 255);
  if (!clean) throw badRequest("diz de que te hei de lembrar");
  if (Number.isNaN(due.getTime())) throw badRequest("diz quando: AAAA-MM-DD HH:MM ou daqui a quantos minutos");
  if (due.getTime() <= Date.now() - 60_000) throw badRequest("essa hora já passou");
  const open = (await listReminders(services)).filter((r) => !r.done_at);
  if (open.length >= MAX_REMINDERS) throw badRequest(`já tens ${MAX_REMINDERS} lembretes por avisar`);
  const row = await addItem<ReminderRow>(services.sp, REMINDERS_LIST, {
    Title: clean,
    DueAt: due.toISOString(),
    Cancelled: false,
    ChatId: chatId ? Number(chatId) : null,
  });
  return toReminder({ ...row, AuthorId: services.user.spId });
}

async function mine(services: Services, id: string): Promise<ReminderRow> {
  const row = await getItem<ReminderRow>(services.sp, REMINDERS_LIST, Number(id));
  if (!row || row.AuthorId !== services.user.spId) throw notFound("lembrete");
  return row;
}

export async function cancelReminder(services: Services, id: string): Promise<Reminder> {
  const row = await mine(services, id);
  if (row.DoneAt) return toReminder(row);
  const done = new Date().toISOString();
  await updateItem(services.sp, REMINDERS_LIST, row.Id, { Cancelled: true, DoneAt: done });
  return toReminder({ ...row, Cancelled: true, DoneAt: done });
}

export async function dueReminders(services: Services, now = new Date()): Promise<Reminder[]> {
  return (await listReminders(services)).filter((r) => !r.done_at && new Date(r.due_at) <= now);
}

/** Told: done (it won't be told again). */
export function markTold(services: Services, id: string): Promise<void> {
  return updateItem(services.sp, REMINDERS_LIST, Number(id), { DoneAt: new Date().toISOString() });
}
