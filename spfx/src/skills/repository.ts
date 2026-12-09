/**
 * Procedures (skills/ of the backend): how a thing is done, for the agent to follow. The user's
 * own (BaioSkills, only theirs) and the organisation's (BaioOrgSkills, read by all, written by
 * the owners of the BAIO site). The agent gets an index of the ones it may follow (active; one of
 * mine hides the organisation's with the same slug) and reads one with use_skill.
 *
 *   listSkills(services, scope)        saveSkill(services, scope, fields, knownTools, id?)
 *   deleteSkill(services, scope, id)   setStatus(services, scope, id, status)
 *   usable(services)                   index(services)   findUsable(services, name)   used(services, skill)
 */

import type { Services } from "../core/context";
import { badRequest, conflict, notFound } from "../core/errors";
import { addItem, deleteItem, getItem, type ItemBase, listItems, noteText, updateItem } from "../core/items";
import { ORG_SKILLS_LIST, SKILLS_LIST } from "../core/lists";
import { getUserSettings } from "../identity/settings";
import { screen } from "./screening";

export const MAX_SKILLS = 60; // personal ones per user
export const INDEX_SIZE = 30; // in the agent's index, the most used first

export type SkillScope = "personal" | "org";
export type SkillStatus = "active" | "archived";

export interface Skill {
  id: string;
  scope: SkillScope;
  slug: string;
  name: string;
  description: string; // "Quando…": what requests it is for
  body: string; // the steps
  status: SkillStatus;
  uses: number;
  last_used_at: string | null;
  updated_at: string;
}

export interface SkillFields {
  name: string;
  description: string;
  body: string;
}

interface SkillRow extends ItemBase {
  Title: string | null;
  Slug: string | null;
  Description: string | null;
  Body: string | null;
  Status: string | null;
  Uses?: number | null;
  LastUsedAt?: string | null;
  AuthorId: number;
}

const listOf = (scope: SkillScope): string => (scope === "org" ? ORG_SKILLS_LIST : SKILLS_LIST);

/** A name -> its slug: lower case, a-z 0-9 and dashes, at most 48 characters. */
export function slugOf(name: string): string {
  const plain = name.normalize("NFKD").replace(/[̀-ͯ]/g, "");
  return plain
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-+|-+$/g, "")
    .slice(0, 48)
    .replace(/-+$/g, "");
}

function toSkill(row: SkillRow, scope: SkillScope): Skill {
  return {
    id: String(row.Id),
    scope,
    slug: row.Slug || slugOf(row.Title ?? ""),
    name: row.Title ?? "",
    description: row.Description ?? "",
    body: row.Body ?? "",
    status: row.Status === "archived" ? "archived" : "active",
    uses: row.Uses ?? 0,
    last_used_at: row.LastUsedAt ?? null,
    updated_at: row.Modified,
  };
}

export async function listSkills(services: Services, scope: SkillScope): Promise<Skill[]> {
  const select = scope === "org" ? "$select=Id,Created,Modified,Title,Slug,Description,Body,Status,AuthorId" : "$select=Id,Created,Modified,Title,Slug,Description,Body,Status,Uses,LastUsedAt,AuthorId";
  const mine = scope === "personal" ? `&$filter=AuthorId eq ${services.user.spId}` : "";
  const rows = await listItems<SkillRow>(services.sp, listOf(scope), `${select}${mine}&$top=500`);
  return rows.map((r) => toSkill(r, scope)).sort((a, b) => b.uses - a.uses || b.updated_at.localeCompare(a.updated_at));
}

/** One line each for name and description; the steps as they are, checked. */
function clean(fields: SkillFields, knownTools: ReadonlySet<string>): SkillFields {
  const one = (s: string, n: number): string => String(s ?? "").split(/\s+/).join(" ").trim().slice(0, n);
  const out = { name: one(fields.name, 60), description: one(fields.description, 200), body: String(fields.body ?? "").trim() };
  if (out.name.length < 3) throw badRequest("o nome tem de ter pelo menos 3 letras");
  if (out.description.length < 8) throw badRequest("diz numa linha quando serve (começa por «Quando…»)");
  if (out.body.length < 20) throw badRequest("os passos são curtos demais");
  if (out.body.length > 6000) throw badRequest("os passos são longos demais (máximo 6000 caracteres)");
  if (!slugOf(out.name)) throw badRequest("o nome precisa de letras ou números");
  const refused = screen(out.name, out.description, out.body, knownTools);
  if (refused) throw badRequest(refused);
  return out;
}

async function owned(services: Services, scope: SkillScope, id: string): Promise<SkillRow> {
  const row = await getItem<SkillRow>(services.sp, listOf(scope), Number(id));
  if (!row || (scope === "personal" && row.AuthorId !== services.user.spId)) throw notFound("procedimento");
  return row;
}

/** A new procedure, or (id) a changed one; the slug comes from the name and is one per scope. */
export async function saveSkill(
  services: Services,
  scope: SkillScope,
  fields: SkillFields,
  knownTools: ReadonlySet<string>,
  id?: string,
): Promise<Skill> {
  const f = clean(fields, knownTools);
  const slug = slugOf(f.name);
  const all = await listSkills(services, scope);
  const clash = all.find((s) => s.slug === slug && s.id !== id);
  if (clash) throw conflict(`já existe um procedimento chamado «${clash.name}»`);
  const values = { Title: f.name, Slug: slug, Description: noteText(f.description), Body: noteText(f.body) };
  if (id) {
    const row = await owned(services, scope, id);
    await updateItem(services.sp, listOf(scope), row.Id, values);
    return toSkill({ ...row, ...values, Modified: new Date().toISOString() }, scope);
  }
  if (scope === "personal" && all.length >= MAX_SKILLS) throw badRequest(`já tens ${MAX_SKILLS} procedimentos: apaga algum primeiro`);
  const row = await addItem<SkillRow>(services.sp, listOf(scope), { ...values, Status: "active", ...(scope === "personal" ? { Uses: 0 } : {}) });
  return toSkill({ ...row, AuthorId: services.user.spId }, scope);
}

export async function setStatus(services: Services, scope: SkillScope, id: string, status: SkillStatus): Promise<void> {
  const row = await owned(services, scope, id);
  await updateItem(services.sp, listOf(scope), row.Id, { Status: status });
}

export async function deleteSkill(services: Services, scope: SkillScope, id: string): Promise<void> {
  const row = await owned(services, scope, id);
  await deleteItem(services.sp, listOf(scope), row.Id);
}

/** The ones the agent may follow: mine that are active, and the organisation's not hidden by one of mine. */
export async function usable(services: Services): Promise<Skill[]> {
  const [mine, org, settings] = await Promise.all([
    listSkills(services, "personal"),
    listSkills(services, "org").catch(() => [] as Skill[]), // no list yet: none
    getUserSettings(services),
  ]);
  const off = new Set(settings.skills_off); // switched off on "O meu agente": kept, never followed
  const active = mine.filter((s) => s.status === "active");
  const taken = new Set(mine.map((s) => s.slug));
  const all = [...active, ...org.filter((s) => s.status === "active" && !taken.has(s.slug))];
  return all.filter((s) => !off.has(s.slug));
}

/** (slug, "Quando…") for the agent's context, the most used first. */
export async function index(services: Services): Promise<[string, string][]> {
  return (await usable(services)).slice(0, INDEX_SIZE).map((s) => [s.slug, s.description]);
}

export async function findUsable(services: Services, name: string): Promise<Skill | null> {
  const slug = slugOf(name);
  return (await usable(services)).find((s) => s.slug === slug) ?? null;
}

/** Followed once more: the most used come first in the index. */
export async function used(services: Services, skill: Skill): Promise<void> {
  if (skill.scope !== "personal") return;
  await updateItem(services.sp, SKILLS_LIST, Number(skill.id), { Uses: skill.uses + 1, LastUsedAt: new Date().toISOString() });
}
