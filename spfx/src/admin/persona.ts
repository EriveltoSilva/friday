/**
 * The persona and the organisation's rules, versioned (admin/routes.py → persona): every save
 * is a new version and becomes the active one; any version can be made active again, the
 * original (agents/prompts.ts) included. Kept in BaioPersona, written by the owners.
 *
 *   listPersonas(services)                  the versions, newest first, the original last
 *   savePersona(services, content, rules)   a new version, active
 *   activatePersona(services, id)           "built-in" for the original
 *   activePersona(services)                 what the agent is told now (cached a minute)
 */

import { PERSONA } from "../agents/prompts";
import type { Services } from "../core/context";
import { badRequest, notFound } from "../core/errors";
import { addItem, type ItemBase, listItems, noteText, updateItem } from "../core/items";
import { PERSONA_LIST } from "../core/lists";
import { requireAdmin } from "./users";

export interface Persona {
  id: string | null; // null: the original
  version: number; // 0: the original
  content: string;
  rules: string;
  active: boolean;
  created_at: string | null;
}

interface PersonaRow extends ItemBase {
  Version: number | null;
  Content: string | null;
  Rules: string | null;
  Active: boolean | null;
}

const BUILT_IN = "built-in";
const MIN_PERSONA = 20;
const MAX_TEXT = 20_000;
const TTL = 60_000; // a new version reaches open pages within a minute

const cached = new WeakMap<object, { at: number; value: { persona: string; rules: string } }>(); // per site connection

async function rows(services: Services): Promise<PersonaRow[]> {
  return listItems<PersonaRow>(
    services.sp,
    PERSONA_LIST,
    "$select=Id,Created,Modified,Version,Content,Rules,Active&$orderby=Id desc&$top=200",
  );
}

function toPersona(row: PersonaRow): Persona {
  return {
    id: String(row.Id),
    version: row.Version ?? 0,
    content: row.Content ?? "",
    rules: row.Rules ?? "",
    active: !!row.Active,
    created_at: row.Created,
  };
}

export async function listPersonas(services: Services): Promise<Persona[]> {
  requireAdmin(services);
  const versions = (await rows(services)).map(toPersona);
  const original: Persona = { id: null, version: 0, content: PERSONA, rules: "", active: !versions.some((v) => v.active), created_at: null };
  return [...versions, original];
}

/** What the agent is told now: the active version, or the original. */
export async function activePersona(services: Services, now = Date.now()): Promise<{ persona: string; rules: string }> {
  const hit = cached.get(services.sp);
  if (hit && now - hit.at < TTL) return hit.value;
  const active = (await rows(services).catch(() => [] as PersonaRow[])).find((r) => r.Active);
  const value = { persona: active?.Content || PERSONA, rules: active?.Rules ?? "" };
  cached.set(services.sp, { at: now, value });
  return value;
}

async function deactivateAll(services: Services, except: number | null): Promise<void> {
  for (const row of await rows(services)) {
    if (row.Active && row.Id !== except) await updateItem(services.sp, PERSONA_LIST, row.Id, { Active: false });
  }
}

export async function savePersona(services: Services, content: string, rules: string): Promise<Persona> {
  requireAdmin(services);
  const text = content.trim();
  if (text.length < MIN_PERSONA) throw badRequest(`a persona é curta demais (${text.length} caracteres; no mínimo ${MIN_PERSONA})`);
  if (text.length > MAX_TEXT || rules.length > MAX_TEXT) throw badRequest(`no máximo ${MAX_TEXT} caracteres em cada campo`);
  const version = Math.max(0, ...(await rows(services)).map((r) => r.Version ?? 0)) + 1;
  const row = await addItem<PersonaRow>(services.sp, PERSONA_LIST, {
    Title: `Versão ${version}`,
    Version: version,
    Content: noteText(text),
    Rules: noteText(rules.trim()),
    Active: true,
  });
  await deactivateAll(services, row.Id);
  cached.delete(services.sp);
  return toPersona({ ...row, Active: true });
}

export async function activatePersona(services: Services, id: string): Promise<void> {
  requireAdmin(services);
  if (id !== BUILT_IN) {
    const row = (await rows(services)).find((r) => String(r.Id) === id);
    if (!row) throw notFound(`versão ${id} da persona`);
    await updateItem(services.sp, PERSONA_LIST, row.Id, { Active: true });
  }
  await deactivateAll(services, id === BUILT_IN ? null : Number(id));
  cached.delete(services.sp);
}
