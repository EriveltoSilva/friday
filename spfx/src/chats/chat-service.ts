/**
 * Conversations: list, create, change, delete, their messages and models, the welcome chat,
 * stopping the agent and folding long conversations (chats/services/chat_services.py).
 */

import { INTRO_TITLE, opener } from "../agents/intro";
import { hasKey, type ModelChoice, offered } from "../agents/providers";
import { cancelRun, rateRun, waitingRuns } from "../agents/runs";
import { DEFAULT_TITLE, summarize } from "../agents/runtime";
import type { Chat, Message } from "../api/types";
import type { Services } from "../core/context";
import { badRequest, notFound } from "../core/errors";
import { patchUserSettings } from "../identity/settings";
import { getProject } from "../projects/repository";
import * as repo from "./repository";

/** The chat as the screen sees it (no summary). */
function shown(chat: repo.ChatRecord): Chat {
  const { id, title, pinned, project_id, model, kind, created_at, updated_at } = chat;
  return { id, title, pinned, project_id, model, kind, created_at, updated_at };
}

export async function ownChat(services: Services, id: string): Promise<repo.ChatRecord> {
  const chat = await repo.getChat(services, id);
  if (!chat) throw notFound("conversa");
  return chat;
}

function checkModel(services: Services, model: string | null | undefined): void {
  if (model && !hasKey(services.settings, model)) throw badRequest(`o modelo ${model} não está disponível`);
}

async function checkProject(services: Services, projectId: string | null | undefined): Promise<void> {
  if (projectId && !(await getProject(services, projectId))) throw notFound("projeto");
}

export async function listChats(services: Services, projectId?: string): Promise<Chat[]> {
  return (await repo.listChats(services, projectId)).map(shown);
}

export interface CreateChatRequest {
  title?: string;
  project_id?: string | null;
  model?: string | null;
}

export async function createChat(services: Services, body: CreateChatRequest = {}): Promise<Chat> {
  await checkProject(services, body.project_id);
  checkModel(services, body.model);
  const title = (body.title ?? "").trim() || DEFAULT_TITLE;
  return shown(await repo.addChat(services, { title, projectId: body.project_id, model: body.model }));
}

/** A chat, with the confirmation it was waiting for when the page was left. */
export async function getChat(services: Services, id: string): Promise<Chat> {
  const chat = shown(await ownChat(services, id));
  const [waiting] = await waitingRuns(services, id);
  const pending = waiting?.state.pending;
  if (pending) {
    chat.pending = { tool_call_id: pending.toolCallId, name: pending.call.name, label: pending.label, text: waiting.state.text };
  }
  return chat;
}

export interface PatchChatRequest {
  title?: string;
  pinned?: boolean;
  project_id?: string | null;
  model?: string | null;
}

export async function patchChat(services: Services, id: string, body: PatchChatRequest): Promise<Chat> {
  const chat = await ownChat(services, id);
  if ("project_id" in body) await checkProject(services, body.project_id);
  if ("model" in body) checkModel(services, body.model);
  const changes: repo.ChatChanges = {};
  if (body.title !== undefined) changes.title = body.title.trim() || chat.title;
  if (body.pinned !== undefined) changes.pinned = body.pinned;
  if ("project_id" in body) changes.projectId = body.project_id ?? null;
  if ("model" in body) changes.model = body.model ?? null;
  await repo.updateChat(services, id, changes);
  return shown({
    ...chat,
    title: changes.title ?? chat.title,
    pinned: changes.pinned ?? chat.pinned,
    project_id: "projectId" in changes ? (changes.projectId ?? null) : chat.project_id,
    model: "model" in changes ? (changes.model ?? null) : chat.model,
  });
}

export async function deleteChat(services: Services, id: string): Promise<void> {
  await ownChat(services, id);
  await repo.deleteChat(services, id);
}

export async function listMessages(services: Services, id: string): Promise<Message[]> {
  await ownChat(services, id);
  return repo.listMessages(services, id);
}

/** 👍/👎 on an answer (0 takes it back). */
export async function rateMessage(services: Services, chatId: string, messageId: string, rating: number): Promise<void> {
  await ownChat(services, chatId);
  await repo.rateMessage(services, messageId, rating || null);
  await rateRun(services, messageId, rating || null).catch(() => undefined); // the quality tab
}

export function listModels(services: Services): ModelChoice[] {
  return offered(services.settings);
}

/** Stop the agent in this conversation (what it wrote so far is kept). */
export function cancel(chatId: string): void {
  cancelRun(chatId);
}

/** The welcome chat: its opener is already there; the user answers it. */
export async function startIntro(services: Services): Promise<Chat> {
  const chat = await repo.addChat(services, { title: INTRO_TITLE, kind: "intro" });
  const first = services.user.name.split(" ")[0] || services.user.login;
  await repo.addMessage(services, chat.id, { seq: 0, role: "assistant", content: opener(first) });
  await patchUserSettings(services, { intro_done: true });
  return shown(chat);
}

/** Long conversation: fold its oldest unsummarised messages into the summary. */
export async function foldOldMessages(services: Services, chatId: string): Promise<void> {
  const { chatFoldAfter, chatKeepRecent } = services.settings;
  const chat = await repo.getChat(services, chatId);
  if (!chat) return;
  const messages = await repo.listMessages(services, chatId);
  if (messages.length - chat.summarized <= chatFoldAfter) return;
  const end = messages.length - chatKeepRecent;
  const summary = await summarize(services, chat.summary, messages.slice(chat.summarized, end));
  if (summary) await repo.updateChat(services, chatId, { summary, summarized: end });
}
