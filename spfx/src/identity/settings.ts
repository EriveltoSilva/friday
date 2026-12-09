/**
 * The user's own settings (identity/ of the backend): one item per user in BaioUserSettings,
 * its Data a JSON object. What is missing takes the defaults.
 */

import { BRIEF_SECTIONS, type BriefPrefs, type UserSettings } from "../api/types";
import type { Services } from "../core/context";
import { addItem, fromJson, type ItemBase, listItems, toJson, updateItem } from "../core/items";
import { USER_SETTINGS_LIST } from "../core/lists";

interface SettingsRow extends ItemBase {
  Data: string | null;
}

export const DEFAULT_BRIEF: BriefPrefs = {
  sections: [...BRIEF_SECTIONS],
  city: "Luanda",
  country: "AO",
  call_me: "",
  spoken: true,
};

export const DEFAULT_USER_SETTINGS: UserSettings = {
  intro_done: false,
  tour_done: false,
  brief: DEFAULT_BRIEF,
  voice_name: "",
  voice_rate: 1,
  m365: true,
  skills_off: [],
};

export const VOICE_RATES = { min: 0.7, max: 1.5 };

/** What was saved, over the defaults (a brief saved before a new section existed keeps its own list). */
function merged(saved: Partial<UserSettings>): UserSettings {
  const brief = { ...DEFAULT_BRIEF, ...(saved.brief ?? {}) };
  brief.sections = brief.sections.filter((s) => (BRIEF_SECTIONS as readonly string[]).includes(s));
  const rate = Number(saved.voice_rate ?? 1);
  const voice_rate = Math.min(VOICE_RATES.max, Math.max(VOICE_RATES.min, Number.isFinite(rate) ? rate : 1));
  const skills_off = Array.isArray(saved.skills_off) ? saved.skills_off.filter((s) => typeof s === "string").slice(0, 200) : [];
  return { ...DEFAULT_USER_SETTINGS, ...saved, brief, voice_rate, skills_off };
}

async function myRow(services: Services): Promise<SettingsRow | null> {
  const rows = await listItems<SettingsRow>(
    services.sp,
    USER_SETTINGS_LIST,
    `$select=Id,Created,Modified,Data&$filter=AuthorId eq ${services.user.spId}&$top=1`,
  );
  return rows[0] ?? null;
}

export async function getUserSettings(services: Services): Promise<UserSettings> {
  const row = await myRow(services);
  return merged(fromJson<Partial<UserSettings>>(row?.Data, {}));
}

export async function patchUserSettings(services: Services, changes: Partial<UserSettings>): Promise<UserSettings> {
  const row = await myRow(services);
  const before = merged(fromJson<Partial<UserSettings>>(row?.Data, {}));
  const next = merged({ ...before, ...changes, brief: { ...before.brief, ...(changes.brief ?? {}) } });
  if (row) await updateItem(services.sp, USER_SETTINGS_LIST, row.Id, { Data: toJson(next) });
  else await addItem(services.sp, USER_SETTINGS_LIST, { Title: services.user.login, Data: toJson(next) });
  return next;
}
