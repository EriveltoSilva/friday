/**
 * The projects pages' operations (projects/services.py): mine only; deleting a project keeps its
 * conversations (they leave the project).
 */

import type { Project } from "../api/types";
import { listChats, updateChat } from "../chats/repository";
import type { Services } from "../core/context";
import { badRequest, notFound } from "../core/errors";
import { addProject, deleteProject, getProject, type ProjectChanges, updateProject } from "./repository";

function checked(changes: ProjectChanges): ProjectChanges {
  if (changes.name !== undefined && !changes.name.trim()) throw badRequest("o projeto precisa de um nome");
  if ((changes.name ?? "").length > 120) throw badRequest("o nome é longo demais (máximo 120)");
  if ((changes.description ?? "").length > 2000) throw badRequest("a descrição é longa demais (máximo 2000)");
  if ((changes.instructions ?? "").length > 20_000) throw badRequest("as instruções são longas demais (máximo 20 000)");
  return changes;
}

export function createProject(services: Services, changes: ProjectChanges): Promise<Project> {
  return addProject(services, checked({ description: "", instructions: "", ...changes }));
}

export async function ownProject(services: Services, id: string): Promise<Project> {
  const project = await getProject(services, id);
  if (!project) throw notFound("projeto");
  return project;
}

export async function patchProject(services: Services, id: string, changes: ProjectChanges): Promise<Project> {
  const project = await ownProject(services, id);
  await updateProject(services, id, checked(changes));
  return { ...project, ...changes, updated_at: new Date().toISOString() };
}

export async function removeProject(services: Services, id: string): Promise<void> {
  await ownProject(services, id);
  const chats = await listChats(services, id);
  await Promise.all(chats.map((c) => updateChat(services, c.id, { projectId: null })));
  await deleteProject(services, id);
}
