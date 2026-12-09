/**
 * The BAIO's "database": SharePoint lists on the BAIO site, one per table of the backend.
 *
 * `ensureLists` makes what is missing (lists and columns) the first time an owner of the site
 * opens the page, so a new column in a later version appears by itself. Each user only reads
 * and changes their own items (ReadSecurity/WriteSecurity = 2); the site's owners see them all
 * (the administration). BaioConfig is read by all and changed only by the owners.
 */

import { AppError } from "./errors";
import type { SpRest } from "./sharepoint";

export const CONFIG_LIST = "BaioConfig";
export const CHATS_LIST = "BaioChats";
export const MESSAGES_LIST = "BaioMessages";
export const RUNS_LIST = "BaioRuns";
export const MEMORIES_LIST = "BaioMemories";
export const PROJECTS_LIST = "BaioProjects";
export const USER_SETTINGS_LIST = "BaioUserSettings";
export const REMINDERS_LIST = "BaioReminders";
export const BRIEFS_LIST = "BaioBriefs";
export const SKILLS_LIST = "BaioSkills";
export const ORG_SKILLS_LIST = "BaioOrgSkills";
export const USAGE_LIST = "BaioUsage";
export const USERS_LIST = "BaioUsers";
export const PERSONA_LIST = "BaioPersona";

type FieldType = "Text" | "Note" | "Number" | "Boolean" | "DateTime";

interface FieldSpec {
  name: string;
  type: FieldType;
  indexed?: boolean;
}

interface ListSpec {
  title: string;
  description: string;
  fields: FieldSpec[];
  own: boolean; // each user sees only their items
  versioned?: boolean; // every change kept (the audit reads the versions)
  indexCreated?: boolean; // filtered by date over the whole list (the administration)
}

const OWN_ITEMS = 2; // ReadSecurity/WriteSecurity: only the items the user created
const NO_WRITES = 4; // WriteSecurity: only who manages the list

export const LISTS: ListSpec[] = [
  {
    title: CONFIG_LIST,
    description: "BAIO: configuração (Title = nome, Value = valor), quando não há tenant properties",
    own: false,
    fields: [{ name: "Value", type: "Note" }],
  },
  {
    title: CHATS_LIST,
    description: "BAIO: conversas",
    own: true,
    fields: [
      { name: "Pinned", type: "Boolean" },
      { name: "ProjectId", type: "Number", indexed: true },
      { name: "Model", type: "Text" },
      { name: "Kind", type: "Text" },
      { name: "Summary", type: "Note" },
      { name: "Summarized", type: "Number" },
    ],
  },
  {
    title: MESSAGES_LIST,
    description: "BAIO: mensagens das conversas",
    own: true,
    fields: [
      { name: "ChatId", type: "Number", indexed: true },
      { name: "Seq", type: "Number" },
      { name: "Role", type: "Text" },
      { name: "Content", type: "Note" },
      { name: "Sources", type: "Note" },
      { name: "Model", type: "Text" },
      { name: "Tokens", type: "Number" },
      { name: "Ms", type: "Number" },
      { name: "ToolCalls", type: "Note" },
      { name: "Rating", type: "Number" },
      { name: "Voice", type: "Boolean" },
    ],
  },
  {
    title: RUNS_LIST,
    description: "BAIO: execuções do agente (o estado de uma confirmação pendente, a auditoria)",
    own: true,
    versioned: true,
    indexCreated: true,
    fields: [
      { name: "ChatId", type: "Number", indexed: true },
      { name: "Status", type: "Text", indexed: true },
      { name: "Model", type: "Text" },
      { name: "State", type: "Note" },
      { name: "Steps", type: "Number" },
      { name: "Tokens", type: "Number" },
      { name: "DurationMs", type: "Number" },
      { name: "AnswerId", type: "Number" },
      { name: "Rating", type: "Number" },
      { name: "Events", type: "Note" },
    ],
  },
  {
    title: MEMORIES_LIST,
    description: "BAIO: o que o BAIO sabe sobre cada utilizador",
    own: true,
    fields: [
      { name: "Category", type: "Text" },
      { name: "Content", type: "Note" },
      { name: "Pinned", type: "Boolean" },
      { name: "Learned", type: "Boolean" },
      { name: "Trust", type: "Text" },
      { name: "LastUsedAt", type: "DateTime" },
    ],
  },
  {
    title: PROJECTS_LIST,
    description: "BAIO: projetos (conversas agrupadas, com instruções)",
    own: true,
    fields: [
      { name: "Description", type: "Note" },
      { name: "Instructions", type: "Note" },
      { name: "Pinned", type: "Boolean" },
    ],
  },
  {
    title: USER_SETTINGS_LIST,
    description: "BAIO: as definições de cada utilizador (JSON)",
    own: true,
    fields: [{ name: "Data", type: "Note" }],
  },
  {
    title: REMINDERS_LIST,
    description: "BAIO: lembretes (Title = o texto)",
    own: true,
    fields: [
      { name: "DueAt", type: "DateTime", indexed: true },
      { name: "DoneAt", type: "DateTime" },
      { name: "Cancelled", type: "Boolean" },
      { name: "ChatId", type: "Number" },
    ],
  },
  {
    title: BRIEFS_LIST,
    description: "BAIO: o resumo do dia de cada utilizador, um por dia (Title = o dia)",
    own: true,
    fields: [
      { name: "Kind", type: "Text" },
      { name: "Sections", type: "Note" },
      { name: "Text", type: "Note" },
      { name: "Spoken", type: "Note" },
      { name: "Model", type: "Text" },
    ],
  },
  {
    title: SKILLS_LIST,
    description: "BAIO: os procedimentos de cada utilizador (Title = o nome)",
    own: true,
    fields: [
      { name: "Slug", type: "Text" },
      { name: "Description", type: "Note" },
      { name: "Body", type: "Note" },
      { name: "Status", type: "Text" },
      { name: "Uses", type: "Number" },
      { name: "LastUsedAt", type: "DateTime" },
    ],
  },
  {
    title: ORG_SKILLS_LIST,
    description: "BAIO: os procedimentos da organização, lidos por todos e escritos pelos donos do site",
    own: false,
    fields: [
      { name: "Slug", type: "Text" },
      { name: "Description", type: "Note" },
      { name: "Body", type: "Note" },
      { name: "Status", type: "Text" },
    ],
  },
  {
    title: USAGE_LIST,
    description: "BAIO: o uso dos modelos, por pessoa, dia e modelo (Title = o nome da pessoa)",
    own: true,
    fields: [
      { name: "DayNum", type: "Number", indexed: true }, // 20261209
      { name: "Model", type: "Text" },
      { name: "Department", type: "Text" },
      { name: "Calls", type: "Number" },
      { name: "Errors", type: "Number" },
      { name: "TokensIn", type: "Number" },
      { name: "TokensOut", type: "Number" },
      { name: "Cost", type: "Number" },
      { name: "Ms", type: "Number" }, // the sum: the average is Ms / Calls
      { name: "FirstMs", type: "Number" },
      { name: "Streams", type: "Number" },
    ],
  },
  {
    title: USERS_LIST,
    description: "BAIO: o que a administração decide sobre cada pessoa (Title = o login), escrito pelos donos",
    own: false,
    fields: [
      { name: "UserId", type: "Number", indexed: true },
      { name: "Department", type: "Text" },
      { name: "Active", type: "Boolean" },
      { name: "Limits", type: "Note" },
    ],
  },
  {
    title: PERSONA_LIST,
    description: "BAIO: as versões da persona e das regras da organização, escritas pelos donos",
    own: false,
    versioned: true,
    fields: [
      { name: "Version", type: "Number" },
      { name: "Content", type: "Note" },
      { name: "Rules", type: "Note" },
      { name: "Active", type: "Boolean" },
    ],
  },
];

/** Make the lists and columns that are missing; a user who can't is told who can. */
export async function ensureLists(sp: SpRest): Promise<void> {
  const existing = await sp.get<{ value: { Title: string }[] }>("/_api/web/lists?$select=Title&$top=5000");
  const titles = new Set(existing.value.map((l) => l.Title));
  try {
    for (const spec of LISTS) {
      if (!titles.has(spec.title)) await createList(sp, spec);
      await ensureFields(sp, spec);
      await ensureTracking(sp, spec);
    }
  } catch (e) {
    if (e instanceof AppError && (e.status === 401 || e.status === 403)) {
      throw new AppError(
        403,
        "O site do BAIO ainda não está preparado. Pede a um dono do site para abrir esta página uma vez.",
      );
    }
    throw e;
  }
}

async function createList(sp: SpRest, spec: ListSpec): Promise<void> {
  await sp.post("/_api/web/lists", {
    Title: spec.title,
    Description: spec.description,
    BaseTemplate: 100, // a custom list
    AllowContentTypes: false,
  });
  await sp.merge(sp.list(spec.title), {
    ReadSecurity: spec.own ? OWN_ITEMS : 1,
    WriteSecurity: spec.own ? OWN_ITEMS : NO_WRITES,
  });
  // the owners see everyone's items, so every query filters by Author: indexed, it keeps
  // working past the list view threshold (5 000 items)
  if (spec.own) await sp.merge(`${sp.list(spec.title)}/fields/getbyinternalnameortitle('Author')`, { Indexed: true });
}

/** Versions and the Created index, on lists made before they were asked for too. */
async function ensureTracking(sp: SpRest, spec: ListSpec): Promise<void> {
  if (spec.versioned) {
    const list = await sp.get<{ EnableVersioning?: boolean }>(`${sp.list(spec.title)}?$select=EnableVersioning`);
    if (!list.EnableVersioning) await sp.merge(sp.list(spec.title), { EnableVersioning: true });
  }
  if (!spec.indexCreated) return;
  const created = `${sp.list(spec.title)}/fields/getbyinternalnameortitle('Created')`;
  const field = await sp.get<{ Indexed?: boolean }>(`${created}?$select=Indexed`);
  if (!field?.Indexed) await sp.merge(created, { Indexed: true });
}

async function ensureFields(sp: SpRest, spec: ListSpec): Promise<void> {
  const res = await sp.get<{ value: { InternalName: string }[] }>(`${sp.list(spec.title)}/fields?$select=InternalName`);
  const have = new Set(res.value.map((f) => f.InternalName));
  for (const field of spec.fields) {
    if (have.has(field.name)) continue;
    await sp.post(`${sp.list(spec.title)}/fields/createfieldasxml`, {
      parameters: { SchemaXml: fieldXml(field), Options: 8 }, // 8: keep this internal name
    });
  }
}

/** The CAML of a column: plain text for Note (no rich text), unlimited length. */
export function fieldXml(field: FieldSpec): string {
  const indexed = field.indexed ? ' Indexed="TRUE"' : "";
  const extra =
    field.type === "Note"
      ? ' RichText="FALSE" NumLines="6" UnlimitedLengthInDocumentLibrary="TRUE"'
      : field.type === "DateTime"
        ? ' Format="DateTime"'
        : "";
  return `<Field Type="${field.type}" Name="${field.name}" StaticName="${field.name}" DisplayName="${field.name}"${indexed}${extra} />`;
}
