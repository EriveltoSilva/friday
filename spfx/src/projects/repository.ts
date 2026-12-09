/** Projects: conversations grouped, with instructions (the BaioProjects list; backend projects/). */

import type { Project } from "../api/types";
import type { Services } from "../core/context";
import { addItem, deleteItem, getItem, type ItemBase, listItems, noteText, updateItem } from "../core/items";
import { PROJECTS_LIST } from "../core/lists";

interface ProjectRow extends ItemBase {
  Title: string | null;
  Description: string | null;
  Instructions: string | null;
  Pinned: boolean | null;
  AuthorId: number;
}

const SELECT = "$select=Id,Created,Modified,Title,Description,Instructions,Pinned,AuthorId";

function toProject(row: ProjectRow): Project {
  return {
    id: String(row.Id),
    name: row.Title ?? "",
    description: row.Description ?? "",
    instructions: row.Instructions ?? "",
    pinned: !!row.Pinned,
    created_at: row.Created,
    updated_at: row.Modified,
    last_activity: row.Modified,
  };
}

export async function listProjects(services: Services): Promise<Project[]> {
  const rows = await listItems<ProjectRow>(
    services.sp,
    PROJECTS_LIST,
    `${SELECT}&$filter=AuthorId eq ${services.user.spId}&$orderby=Modified desc&$top=500`,
  );
  return rows.map(toProject);
}

export async function getProject(services: Services, id: string): Promise<Project | null> {
  const row = await getItem<ProjectRow>(services.sp, PROJECTS_LIST, Number(id));
  return row && row.AuthorId === services.user.spId ? toProject(row) : null;
}

export interface ProjectChanges {
  name?: string;
  description?: string;
  instructions?: string;
  pinned?: boolean;
}

function fieldsOf(changes: ProjectChanges): Record<string, unknown> {
  const fields: Record<string, unknown> = {};
  if (changes.name !== undefined) fields.Title = changes.name.trim().slice(0, 255);
  if (changes.description !== undefined) fields.Description = noteText(changes.description);
  if (changes.instructions !== undefined) fields.Instructions = noteText(changes.instructions);
  if (changes.pinned !== undefined) fields.Pinned = changes.pinned;
  return fields;
}

export async function addProject(services: Services, changes: ProjectChanges): Promise<Project> {
  const row = await addItem<ProjectRow>(services.sp, PROJECTS_LIST, { Pinned: false, ...fieldsOf(changes) });
  return toProject({ ...row, AuthorId: services.user.spId });
}

export function updateProject(services: Services, id: string, changes: ProjectChanges): Promise<void> {
  return updateItem(services.sp, PROJECTS_LIST, Number(id), fieldsOf(changes));
}

export function deleteProject(services: Services, id: string): Promise<void> {
  return deleteItem(services.sp, PROJECTS_LIST, Number(id));
}
