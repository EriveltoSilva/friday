/**
 * What the BAIO knows about the user: the BaioMemories list (memories/ of the backend).
 *
 *   listMemories(services)                 all of mine, the pinned first, then the newest
 *   addMemory / updateMemory / deleteMemory
 *   searchMemories(memories, text, limit)  the closest by words (pure: the backend used
 *                                          embeddings too; words are enough for a few hundred)
 */

import type { Services } from "../core/context";
import { addItem, deleteItem, type ItemBase, listItems, noteText, updateItem } from "../core/items";
import { MEMORIES_LIST } from "../core/lists";

export type MemoryCategory = "preferencia" | "funcao" | "projeto" | "pessoa" | "outro";
export type MemoryTrust = "trusted" | "auto" | "untrusted";
export const CATEGORIES: MemoryCategory[] = ["preferencia", "funcao", "projeto", "pessoa", "outro"];

/** A fact the BAIO knows about the user. */
export interface Memory {
  id: string;
  category: MemoryCategory;
  content: string;
  pinned: boolean;
  learned: boolean; // learned from a conversation (false: written by the user)
  // untrusted: learned after reading what others wrote, or it reads like an instruction;
  // never used until the user vouches for it
  trust: MemoryTrust;
  created_at: string;
  updated_at: string;
  last_used_at: string | null;
}

interface MemoryRow extends ItemBase {
  Category: string | null;
  Content: string | null;
  Pinned: boolean | null;
  Learned: boolean | null;
  Trust: string | null;
  LastUsedAt: string | null;
}

const SELECT = "$select=Id,Created,Modified,Category,Content,Pinned,Learned,Trust,LastUsedAt";

function toMemory(row: MemoryRow): Memory {
  return {
    id: String(row.Id),
    category: (CATEGORIES as string[]).includes(row.Category ?? "") ? (row.Category as MemoryCategory) : "outro",
    content: row.Content ?? "",
    pinned: !!row.Pinned,
    learned: !!row.Learned,
    trust: (row.Trust as MemoryTrust) || "auto",
    created_at: row.Created,
    updated_at: row.Modified,
    last_used_at: row.LastUsedAt,
  };
}

export async function listMemories(services: Services): Promise<Memory[]> {
  const rows = await listItems<MemoryRow>(
    services.sp,
    MEMORIES_LIST,
    `${SELECT}&$filter=AuthorId eq ${services.user.spId}&$orderby=Id desc&$top=5000`,
  );
  return rows.map(toMemory).sort((a, b) => Number(b.pinned) - Number(a.pinned));
}

export interface NewMemory {
  category: MemoryCategory;
  content: string;
  pinned?: boolean;
  learned?: boolean;
  trust?: MemoryTrust;
}

export async function addMemory(services: Services, memory: NewMemory): Promise<Memory> {
  const row = await addItem<MemoryRow>(services.sp, MEMORIES_LIST, {
    Title: memory.content.slice(0, 250),
    Category: memory.category,
    Content: noteText(memory.content),
    Pinned: !!memory.pinned,
    Learned: memory.learned ?? true,
    Trust: memory.trust ?? "auto",
  });
  return toMemory(row);
}

export async function updateMemory(services: Services, id: string, patch: Partial<NewMemory>): Promise<void> {
  const fields: Record<string, unknown> = {};
  if (patch.content !== undefined) {
    fields.Content = noteText(patch.content);
    fields.Title = patch.content.slice(0, 250);
  }
  if (patch.category !== undefined) fields.Category = patch.category;
  if (patch.pinned !== undefined) fields.Pinned = patch.pinned;
  if (patch.trust !== undefined) fields.Trust = patch.trust;
  await updateItem(services.sp, MEMORIES_LIST, Number(id), fields);
}

export function deleteMemory(services: Services, id: string): Promise<void> {
  return deleteItem(services.sp, MEMORIES_LIST, Number(id));
}

/** The facts were used for an answer (the memory page shows when). Not awaited by callers. */
export async function touchMemories(services: Services, ids: string[]): Promise<void> {
  const now = new Date().toISOString();
  await Promise.all(ids.map((id) => updateItem(services.sp, MEMORIES_LIST, Number(id), { LastUsedAt: now })));
}

const words = (text: string): string[] =>
  text
    .toLowerCase()
    .normalize("NFD")
    .replace(/[̀-ͯ]/g, "")
    .split(/[^a-z0-9]+/)
    .filter((w) => w.length > 2);

/** The memories that share most words with `text` (a word's stem: its first 5 letters). */
export function searchMemories(memories: Memory[], text: string, limit: number): Memory[] {
  const wanted = new Set(words(text).map((w) => w.slice(0, 5)));
  if (!wanted.size) return [];
  const scored = memories.map((m) => {
    const have = new Set(words(m.content).map((w) => w.slice(0, 5)));
    let score = 0;
    wanted.forEach((w) => {
      if (have.has(w)) score++;
    });
    return { m, score };
  });
  return scored
    .filter((s) => s.score > 0)
    .sort((a, b) => b.score - a.score)
    .slice(0, limit)
    .map((s) => s.m);
}
