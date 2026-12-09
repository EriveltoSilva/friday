/**
 * Conversations and their messages: the BaioChats and BaioMessages lists.
 *
 * A chat's "updated_at" is its item's Modified: every new message touches the chat
 * (touchChat), so the sidebar's order follows the last activity.
 */

import type { Chat, Message, Source, ToolUse } from "../api/types";
import type { Services } from "../core/context";
import {
  addItem,
  deleteItem,
  fromJson,
  getItem,
  type ItemBase,
  listItems,
  noteText,
  toJson,
  updateItem,
} from "../core/items";
import { CHATS_LIST, MESSAGES_LIST } from "../core/lists";

interface ChatRow extends ItemBase {
  Title: string | null;
  Pinned: boolean | null;
  ProjectId: number | null;
  Model: string | null;
  Kind: string | null;
  Summary: string | null;
  Summarized: number | null;
  AuthorId: number;
}

interface MessageRow extends ItemBase {
  ChatId: number;
  Seq: number;
  Role: string;
  Content: string | null;
  Sources: string | null;
  Model: string | null;
  Tokens: number | null;
  Ms: number | null;
  ToolCalls: string | null;
  Rating: number | null;
  Voice: boolean | null;
}

/** A chat as the services see it: the screen's Chat plus the summary. */
export interface ChatRecord extends Chat {
  summary: string;
  summarized: number; // messages folded into the summary
}

const CHAT_SELECT = "$select=Id,Created,Modified,Title,Pinned,ProjectId,Model,Kind,Summary,Summarized,AuthorId";
const MESSAGE_SELECT = "$select=Id,Created,Modified,ChatId,Seq,Role,Content,Sources,Model,Tokens,Ms,ToolCalls,Rating,Voice";

function toChat(row: ChatRow): ChatRecord {
  return {
    id: String(row.Id),
    title: row.Title ?? "",
    pinned: !!row.Pinned,
    project_id: row.ProjectId ? String(row.ProjectId) : null,
    model: row.Model || null,
    kind: row.Kind === "intro" ? "intro" : "chat",
    created_at: row.Created,
    updated_at: row.Modified,
    summary: row.Summary ?? "",
    summarized: row.Summarized ?? 0,
  };
}

function toMessage(row: MessageRow): Message {
  return {
    id: String(row.Id),
    role: row.Role === "user" ? "user" : "assistant",
    content: row.Content ?? "",
    sources: fromJson<Source[]>(row.Sources, []),
    model: row.Model,
    tokens: row.Tokens,
    ms: row.Ms,
    voice: !!row.Voice,
    tool_calls: fromJson<ToolUse[]>(row.ToolCalls, []),
    rating: row.Rating,
    created_at: row.Created,
  };
}

const mine = (services: Services): string => `AuthorId eq ${services.user.spId}`;

export async function listChats(services: Services, projectId?: string): Promise<ChatRecord[]> {
  const project = projectId ? ` and ProjectId eq ${Number(projectId)}` : "";
  const rows = await listItems<ChatRow>(
    services.sp,
    CHATS_LIST,
    `${CHAT_SELECT}&$filter=${mine(services)}${project}&$orderby=Modified desc&$top=500`,
  );
  return rows.map(toChat);
}

/** One of my chats, or null (another's, or gone). */
export async function getChat(services: Services, id: string): Promise<ChatRecord | null> {
  const row = await getItem<ChatRow>(services.sp, CHATS_LIST, Number(id));
  return row && row.AuthorId === services.user.spId ? toChat(row) : null;
}

export interface NewChat {
  title: string;
  projectId?: string | null;
  model?: string | null;
  kind?: "chat" | "intro";
}

export async function addChat(services: Services, chat: NewChat): Promise<ChatRecord> {
  const row = await addItem<ChatRow>(services.sp, CHATS_LIST, {
    Title: chat.title,
    ProjectId: chat.projectId ? Number(chat.projectId) : null,
    Model: chat.model ?? null,
    Kind: chat.kind ?? "chat",
    Pinned: false,
    Summary: "",
    Summarized: 0,
  });
  return toChat({ ...row, AuthorId: services.user.spId });
}

export interface ChatChanges {
  title?: string;
  pinned?: boolean;
  projectId?: string | null;
  model?: string | null;
  summary?: string;
  summarized?: number;
}

/** Change a chat (any field given); with none, it is only touched (its Modified moves). */
export async function updateChat(services: Services, id: string, changes: ChatChanges): Promise<void> {
  const fields: Record<string, unknown> = {};
  if (changes.title !== undefined) fields.Title = changes.title.slice(0, 255);
  if (changes.pinned !== undefined) fields.Pinned = changes.pinned;
  if (changes.projectId !== undefined) fields.ProjectId = changes.projectId ? Number(changes.projectId) : null;
  if (changes.model !== undefined) fields.Model = changes.model;
  if (changes.summary !== undefined) fields.Summary = noteText(changes.summary);
  if (changes.summarized !== undefined) fields.Summarized = changes.summarized;
  if (!Object.keys(fields).length) fields.Pinned = (await getChat(services, id))?.pinned ?? false;
  await updateItem(services.sp, CHATS_LIST, Number(id), fields);
}

/** A chat and its messages (the messages first: a chat is never left half-deleted and hidden). */
export async function deleteChat(services: Services, id: string): Promise<void> {
  const messages = await listMessages(services, id);
  for (const m of messages) await deleteItem(services.sp, MESSAGES_LIST, Number(m.id));
  await deleteItem(services.sp, CHATS_LIST, Number(id));
}

export async function listMessages(services: Services, chatId: string): Promise<Message[]> {
  const rows = await listItems<MessageRow>(
    services.sp,
    MESSAGES_LIST,
    `${MESSAGE_SELECT}&$filter=ChatId eq ${Number(chatId)} and ${mine(services)}&$orderby=Seq,Id&$top=5000`,
  );
  return rows.map(toMessage);
}

export interface NewMessage {
  seq: number;
  role: "user" | "assistant";
  content: string;
  sources?: Source[];
  model?: string | null;
  tokens?: number | null;
  ms?: number | null;
  toolCalls?: ToolUse[];
  voice?: boolean;
}

export async function addMessage(services: Services, chatId: string, m: NewMessage): Promise<Message> {
  const row = await addItem<MessageRow>(services.sp, MESSAGES_LIST, {
    Title: `${chatId}/${m.seq}`,
    ChatId: Number(chatId),
    Seq: m.seq,
    Role: m.role,
    Content: noteText(m.content),
    Sources: toJson(m.sources ?? []),
    Model: m.model ?? null,
    Tokens: m.tokens ?? null,
    Ms: m.ms ?? null,
    ToolCalls: toJson(m.toolCalls ?? []),
    Voice: !!m.voice,
  });
  return toMessage(row);
}

export function deleteMessage(services: Services, id: string): Promise<void> {
  return deleteItem(services.sp, MESSAGES_LIST, Number(id));
}

export function rateMessage(services: Services, id: string, rating: number | null): Promise<void> {
  return updateItem(services.sp, MESSAGES_LIST, Number(id), { Rating: rating });
}

/** My latest messages in every chat, for search_history (newest first). */
export async function recentMessagesOfMine(
  services: Services,
  limit = 2000,
): Promise<(Message & { chat_id: string })[]> {
  const rows = await listItems<MessageRow>(
    services.sp,
    MESSAGES_LIST,
    `${MESSAGE_SELECT}&$filter=${mine(services)}&$orderby=Id desc&$top=${limit}`,
  );
  return rows.slice(0, limit).map((r) => ({ ...toMessage(r), chat_id: String(r.ChatId) }));
}
