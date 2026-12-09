/**
 * The memory page's operations (memories/services.py): what the user writes is trusted (their
 * own words) but never a sensitive number; a fact changed by them becomes trusted too.
 */

import { isSensitive, saveFact } from "../agents/memory";
import type { Services } from "../core/context";
import { badRequest, notFound } from "../core/errors";
import { CATEGORIES, deleteMemory, listMemories, type Memory, type MemoryCategory, type MemoryTrust, updateMemory } from "./repository";

const SENSITIVE = "isso parece um dado sensível (número de conta, cartão, NIF): não guardo";

export async function createMemory(services: Services, content: string, category: string, pinned = false): Promise<Memory> {
  const memory = await saveFact(services, content, category, { pinned, trust: "trusted", learned: false });
  if (!memory) throw badRequest(content.trim() ? SENSITIVE : "escreve o facto");
  return memory;
}

export interface MemoryPatch {
  content?: string;
  category?: MemoryCategory;
  pinned?: boolean;
  trust?: MemoryTrust;
}

async function own(services: Services, id: string): Promise<Memory> {
  const found = (await listMemories(services)).find((m) => m.id === id);
  if (!found) throw notFound("facto");
  return found;
}

export async function patchMemory(services: Services, id: string, patch: MemoryPatch): Promise<Memory> {
  const memory = await own(services, id);
  const changes: MemoryPatch = {};
  const content = patch.content?.split(/\s+/).join(" ").trim();
  if (content !== undefined && content !== memory.content) {
    if (!content) throw badRequest("escreve o facto");
    if (isSensitive(content)) throw badRequest(SENSITIVE);
    changes.content = content;
    changes.trust = "trusted"; // now in the user's own words
  }
  if (patch.category !== undefined && CATEGORIES.includes(patch.category)) changes.category = patch.category;
  if (patch.pinned !== undefined) changes.pinned = patch.pinned;
  if (patch.trust !== undefined) changes.trust = patch.trust;
  await updateMemory(services, id, changes);
  return { ...memory, ...changes, updated_at: new Date().toISOString() };
}

export async function removeMemory(services: Services, id: string): Promise<void> {
  await own(services, id);
  await deleteMemory(services, id);
}

/** "Esquecer tudo": every fact of mine. */
export async function forgetAll(services: Services): Promise<void> {
  for (const m of await listMemories(services)) await deleteMemory(services, m.id);
}
