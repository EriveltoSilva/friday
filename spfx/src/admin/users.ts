/**
 * The people of the BAIO, as the administration sees them (admin/routes.py → users):
 *
 *   listUsers(services)                    who used the BAIO site, owners first
 *   setAdmin(services, id, true)           an administrator is an owner of the BAIO site
 *   patchUser(services, id, {active, department, limits})   kept in BaioUsers
 *   myPolicy(services)                     what applies to me now: active, department, limits
 *
 * BaioUsers is read by everyone (each page reads its own line) and written by the owners.
 * Everything runs in the browser, so a blocked user who knows how could still call the model
 * with the key: this is the organisation's rule, applied by the page, not a lock.
 */

import { NO_LIMITS, type ToolLimit, type UserLimits } from "../agents/rates";
import type { Services } from "../core/context";
import { forbidden, notFound } from "../core/errors";
import { addItem, fromJson, type ItemBase, listItems, toJson, updateItem } from "../core/items";
import { USERS_LIST } from "../core/lists";

export interface UserSummary {
  id: number; // their id on the BAIO site
  name: string;
  email: string;
  login: string;
  admin: boolean;
  department: string;
  active: boolean;
  limits: UserLimits;
}

export interface UserPolicy {
  active: boolean;
  department: string;
  limits: UserLimits;
}

export type UserChanges = Partial<Pick<UserSummary, "active" | "department" | "limits">>;

interface UserRow extends ItemBase {
  Title: string;
  UserId: number;
  Department: string | null;
  Active: boolean | null;
  Limits: string | null;
}

interface SiteUser {
  Id: number;
  Title: string;
  Email: string;
  LoginName: string;
}

const POLICY_TTL = 60_000; // a change by the administrator reaches an open page within a minute
const OWNERS = "/_api/web/associatedownergroup/users";
const MAX_DEPARTMENT = 128;

const cached = new WeakMap<object, { at: number; userId: number; policy: UserPolicy }>(); // per site connection

export function requireAdmin(services: Services): void {
  if (!services.user.isAdmin) throw forbidden("só os administradores do BAIO (donos do site) podem fazer isto");
}

/** The limits saved, cleaned: whole numbers, 0 or more. */
function cleanLimit(value: unknown): ToolLimit | null {
  if (!value || typeof value !== "object") return null;
  const v = value as Partial<ToolLimit>;
  const n = (x: unknown): number => Math.max(0, Math.floor(Number(x) || 0));
  return { per_minute: n(v.per_minute), per_hour: n(v.per_hour) };
}

export function cleanLimits(value: unknown): UserLimits {
  const raw = (value ?? {}) as { every?: unknown; tools?: Record<string, unknown> };
  const tools: Record<string, ToolLimit> = {};
  for (const [name, limit] of Object.entries(raw.tools ?? {})) {
    const clean = cleanLimit(limit);
    if (clean) tools[name] = clean;
  }
  return { every: cleanLimit(raw.every), tools };
}

function policyOf(row: UserRow | undefined): UserPolicy {
  if (!row) return { active: true, department: "", limits: NO_LIMITS };
  return {
    active: row.Active !== false,
    department: row.Department ?? "",
    limits: cleanLimits(fromJson<unknown>(row.Limits, {})),
  };
}

async function rowOf(services: Services, userId: number): Promise<UserRow | undefined> {
  const rows = await listItems<UserRow>(
    services.sp,
    USERS_LIST,
    `$select=Id,Created,Modified,Title,UserId,Department,Active,Limits&$filter=UserId eq ${userId}&$top=1`,
  );
  return rows[0];
}

/** What applies to me now (cached a minute); no line: active, the default limits. */
export async function myPolicy(services: Services, now = Date.now()): Promise<UserPolicy> {
  const id = services.user.spId;
  const hit = cached.get(services.sp);
  if (hit && hit.userId === id && now - hit.at < POLICY_TTL) return hit.policy;
  const policy = policyOf(await rowOf(services, id).catch(() => undefined));
  cached.set(services.sp, { at: now, userId: id, policy });
  return policy;
}

/** Stop here when the administrator turned this user off. */
export async function mustBeActive(services: Services): Promise<UserPolicy> {
  const policy = await myPolicy(services);
  if (!policy.active) throw forbidden("o administrador desativou o teu acesso ao BAIO: fala com ele se precisares");
  return policy;
}

/** Everyone the BAIO site knows (people, not groups or system accounts), owners first. */
export async function listUsers(services: Services): Promise<UserSummary[]> {
  requireAdmin(services);
  const [people, owners, rows] = await Promise.all([
    services.sp.get<{ value: SiteUser[] }>("/_api/web/siteusers?$select=Id,Title,Email,LoginName&$filter=PrincipalType eq 1&$top=5000"),
    services.sp.get<{ value: { Id: number }[] }>(`${OWNERS}?$select=Id`),
    listItems<UserRow>(services.sp, USERS_LIST, "$select=Id,Created,Modified,Title,UserId,Department,Active,Limits&$top=5000"),
  ]);
  const admins = new Set(owners.value.map((o) => o.Id));
  const byUser = new Map(rows.map((r) => [r.UserId, r]));
  return people.value
    .filter((p) => p.Email || byUser.has(p.Id)) // "System Account", apps: no email
    .map((p) => ({ id: p.Id, name: p.Title, email: p.Email, login: p.LoginName, admin: admins.has(p.Id), ...policyOf(byUser.get(p.Id)) }))
    .sort((a, b) => Number(b.admin) - Number(a.admin) || a.name.localeCompare(b.name, "pt"));
}

async function findUser(services: Services, id: number): Promise<UserSummary> {
  const user = (await listUsers(services)).find((u) => u.id === id);
  if (!user) throw notFound(`utilizador ${id}`);
  return user;
}

/** Make someone an administrator (an owner of the BAIO site), or not. Never oneself. */
export async function setAdmin(services: Services, id: number, admin: boolean): Promise<UserSummary> {
  requireAdmin(services);
  if (id === services.user.spId) throw forbidden("não podes mudar o teu próprio papel");
  const user = await findUser(services, id);
  if (user.admin !== admin) {
    if (admin) await services.sp.post(OWNERS, { LoginName: user.login });
    else await services.sp.post(`${OWNERS}/removebyid(${id})`, {});
  }
  return { ...user, admin };
}

/** Active, department, tool limits: kept in this user's line of BaioUsers. */
export async function patchUser(services: Services, id: number, changes: UserChanges): Promise<UserSummary> {
  requireAdmin(services);
  if (id === services.user.spId && changes.active === false) throw forbidden("não podes desativar a tua própria conta");
  const user = await findUser(services, id);
  const next = {
    active: changes.active ?? user.active,
    department: (changes.department ?? user.department).trim().slice(0, MAX_DEPARTMENT),
    limits: changes.limits ? cleanLimits(changes.limits) : user.limits,
  };
  const fields = { Title: user.login, UserId: id, Active: next.active, Department: next.department, Limits: toJson(next.limits) };
  const row = await rowOf(services, id);
  if (row) await updateItem(services.sp, USERS_LIST, row.Id, fields);
  else await addItem(services.sp, USERS_LIST, fields);
  if (id === services.user.spId) cached.delete(services.sp);
  return { ...user, ...next };
}
