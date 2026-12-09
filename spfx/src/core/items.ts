/**
 * Items of a SharePoint list: the few operations the repositories need.
 *
 *   const rows = await listItems<ChatRow>(sp, CHATS_LIST, "$orderby=Modified desc&$top=200");
 *   const row = await addItem<ChatRow>(sp, CHATS_LIST, { Title: "Nova conversa" });
 *
 * Every item has Id, Created and Modified (ISO strings) besides its own columns.
 */

import { AppError } from "./errors";
import type { SpRest } from "./sharepoint";

export interface ItemBase {
  Id: number;
  Created: string;
  Modified: string;
}

interface Page<T> {
  value: T[];
  "odata.nextLink"?: string;
}

const MAX_PAGES = 20; // 20 × 5000 items: a guard, never reached by one user

/** All the items a query returns, following SharePoint's paging. */
export async function listItems<T>(sp: SpRest, list: string, query = ""): Promise<T[]> {
  const out: T[] = [];
  let url: string | undefined = `${sp.list(list)}/items${query ? `?${query}` : ""}`;
  for (let page = 0; url && page < MAX_PAGES; page++) {
    const res: Page<T> = await sp.get<Page<T>>(url);
    out.push(...res.value);
    url = res["odata.nextLink"];
  }
  return out;
}

/** One item, or null when it doesn't exist (or isn't the user's: item-level security). */
export async function getItem<T>(sp: SpRest, list: string, id: number): Promise<T | null> {
  try {
    return await sp.get<T>(`${sp.list(list)}/items(${id})`);
  } catch (e) {
    if (e instanceof AppError && (e.status === 404 || e.status === 400)) return null;
    throw e;
  }
}

export function addItem<T>(sp: SpRest, list: string, fields: Record<string, unknown>): Promise<T> {
  return sp.post<T>(`${sp.list(list)}/items`, fields);
}

export function updateItem(sp: SpRest, list: string, id: number, fields: Record<string, unknown>): Promise<void> {
  return sp.merge(`${sp.list(list)}/items(${id})`, fields);
}

export function deleteItem(sp: SpRest, list: string, id: number): Promise<void> {
  return sp.remove(`${sp.list(list)}/items(${id})`);
}

/** A JSON column read back (an empty or broken one gives `fallback`). */
export function fromJson<T>(raw: string | null | undefined, fallback: T): T {
  if (!raw) return fallback;
  try {
    return JSON.parse(raw) as T;
  } catch {
    return fallback;
  }
}

const NOTE_MAX = 60_000; // a plain multi-line column holds 63 999 characters

/** A value for a JSON column; too big, it is cut where it does least harm (the caller's `shrink`). */
export function toJson(value: unknown): string {
  const text = JSON.stringify(value);
  if (text.length > NOTE_MAX) throw new AppError(413, `valor grande demais para guardar (${text.length} caracteres)`);
  return text;
}

/** Text for a Note column, cut to what it holds. */
export function noteText(text: string): string {
  return text.length > NOTE_MAX ? `${text.slice(0, NOTE_MAX - 1)}…` : text;
}
