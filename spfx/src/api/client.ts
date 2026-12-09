/**
 * What the screens call: the backend's routes, as methods, over the services in the browser.
 * The same names and shapes as the web app's lib/api.ts calls, so the screens read alike.
 *
 *   const api = new BaioApi(services);
 *   const chat = await api.createChat({});
 *   for await (const e of api.ask(chat.id, "Olá")) ...
 */

import * as answers from "../chats/answer-service";
import * as chats from "../chats/chat-service";
import type { CurrentUser, Services } from "../core/context";
import { getUserSettings, patchUserSettings } from "../identity/settings";
import type { BriefKind } from "../brief/compose";
import * as reminders from "../brief/reminders";
import * as brief from "../brief/service";
import * as memories from "../memories/service";
import { listMemories } from "../memories/repository";
import type { ProjectChanges } from "../projects/repository";
import { listProjects } from "../projects/repository";
import * as projects from "../projects/service";
import { TOOLS } from "../agents/tools";
import * as skills from "../skills/repository";
import * as persona from "../admin/persona";
import * as quality from "../admin/quality";
import * as users from "../admin/users";
import { defaultLimit, type ToolLimit } from "../agents/rates";
import { lastError } from "../core/last-error";
import { usageReport, type UsageReport } from "../usage/report";
import type { AnswerEvent, Brief, BriefSummary, Chat, Memory, Message, Model, Project, UserSettings } from "./types";

export class BaioApi {
  constructor(private readonly services: Services) {}

  get user(): CurrentUser {
    return this.services.user;
  }

  // ---------------------------------------------------------------- conversations

  listChats(projectId?: string): Promise<Chat[]> {
    return chats.listChats(this.services, projectId);
  }

  createChat(body: chats.CreateChatRequest = {}): Promise<Chat> {
    return chats.createChat(this.services, body);
  }

  getChat(id: string): Promise<Chat> {
    return chats.getChat(this.services, id);
  }

  patchChat(id: string, body: chats.PatchChatRequest): Promise<Chat> {
    return chats.patchChat(this.services, id, body);
  }

  deleteChat(id: string): Promise<void> {
    return chats.deleteChat(this.services, id);
  }

  listMessages(chatId: string): Promise<Message[]> {
    return chats.listMessages(this.services, chatId);
  }

  rate(chatId: string, messageId: string, rating: number): Promise<void> {
    return chats.rateMessage(this.services, chatId, messageId, rating);
  }

  models(): Model[] {
    return chats.listModels(this.services);
  }

  cancel(chatId: string): void {
    chats.cancel(chatId);
  }

  startIntro(): Promise<Chat> {
    return chats.startIntro(this.services);
  }

  // ---------------------------------------------------------------- answers (streamed)

  /** `voice`: the question was spoken (marked so, and the answer is written to be heard). */
  ask(chatId: string, content: string, options: answers.AskOptions = {}): AsyncGenerator<AnswerEvent> {
    return answers.ask(this.services, chatId, content, options);
  }

  retry(chatId: string): AsyncGenerator<AnswerEvent> {
    return answers.retry(this.services, chatId);
  }

  confirm(chatId: string, callId: string, approve: boolean, options: answers.AskOptions = {}): AsyncGenerator<AnswerEvent> {
    return answers.confirm(this.services, chatId, callId, approve, options);
  }

  // ---------------------------------------------------------------- projects

  listProjects(): Promise<Project[]> {
    return listProjects(this.services);
  }

  createProject(body: ProjectChanges): Promise<Project> {
    return projects.createProject(this.services, body);
  }

  getProject(id: string): Promise<Project> {
    return projects.ownProject(this.services, id);
  }

  patchProject(id: string, body: ProjectChanges): Promise<Project> {
    return projects.patchProject(this.services, id, body);
  }

  deleteProject(id: string): Promise<void> {
    return projects.removeProject(this.services, id);
  }

  // ---------------------------------------------------------------- memory

  listMemories(): Promise<Memory[]> {
    return listMemories(this.services);
  }

  addMemory(content: string, category: string): Promise<Memory> {
    return memories.createMemory(this.services, content, category);
  }

  patchMemory(id: string, body: memories.MemoryPatch): Promise<Memory> {
    return memories.patchMemory(this.services, id, body);
  }

  deleteMemory(id: string): Promise<void> {
    return memories.removeMemory(this.services, id);
  }

  forgetAllMemories(): Promise<void> {
    return memories.forgetAll(this.services);
  }

  // ---------------------------------------------------------------- the day

  /** Is there Microsoft 365 here (agenda, email, tasks)? */
  get hasGraph(): boolean {
    return this.services.graph !== null;
  }

  brief(kind: BriefKind = "day", refresh = false): Promise<Brief> {
    return brief.today(this.services, { kind, refresh });
  }

  briefHistory(): Promise<BriefSummary[]> {
    return brief.history(this.services);
  }

  briefOfDay(day: string, kind: BriefKind = "day"): Promise<Brief> {
    return brief.ofDay(this.services, day, kind);
  }

  listReminders(): Promise<reminders.Reminder[]> {
    return reminders.listReminders(this.services);
  }

  addReminder(text: string, due: Date): Promise<reminders.Reminder> {
    return reminders.remind(this.services, text, due);
  }

  cancelReminder(id: string): Promise<reminders.Reminder> {
    return reminders.cancelReminder(this.services, id);
  }

  /** The reminders due now, marked as told (each is told once). */
  async takeDueReminders(): Promise<reminders.Reminder[]> {
    const due = await reminders.dueReminders(this.services);
    await Promise.all(due.map((r) => reminders.markTold(this.services, r.id)));
    return due;
  }

  // ---------------------------------------------------------------- procedures

  listSkills(scope: skills.SkillScope): Promise<skills.Skill[]> {
    return skills.listSkills(this.services, scope);
  }

  saveSkill(scope: skills.SkillScope, fields: skills.SkillFields, id?: string): Promise<skills.Skill> {
    return skills.saveSkill(this.services, scope, fields, new Set(TOOLS.keys()), id);
  }

  setSkillStatus(scope: skills.SkillScope, id: string, status: skills.SkillStatus): Promise<void> {
    return skills.setStatus(this.services, scope, id, status);
  }

  deleteSkill(scope: skills.SkillScope, id: string): Promise<void> {
    return skills.deleteSkill(this.services, scope, id);
  }

  // ---------------------------------------------------------------- settings

  getSettings(): Promise<UserSettings> {
    return getUserSettings(this.services);
  }

  patchSettings(changes: Partial<UserSettings>): Promise<UserSettings> {
    return patchUserSettings(this.services, changes);
  }

  /** The last error seen here, masked, for a support request ("" when there was none). */
  lastError(): string {
    return lastError("BAIO web part");
  }

  /** Can Microsoft 365 be read? "" when it can, else why not. */
  async checkM365(): Promise<string> {
    if (!this.services.graph) return "Não há Microsoft 365 nesta página.";
    try {
      await this.services.graph.get("/me?$select=id");
      return "";
    } catch (e) {
      return e instanceof Error ? e.message : String(e);
    }
  }

  // ---------------------------------------------------------------- administration (owners)

  listUsers(): Promise<users.UserSummary[]> {
    return users.listUsers(this.services);
  }

  setAdmin(id: number, admin: boolean): Promise<users.UserSummary> {
    return users.setAdmin(this.services, id, admin);
  }

  patchUser(id: number, changes: users.UserChanges): Promise<users.UserSummary> {
    return users.patchUser(this.services, id, changes);
  }

  /** Every tool's name, and the limit everyone has when nothing is set for them. */
  toolLimitDefaults(): { tools: string[]; every: ToolLimit } {
    return { tools: [...TOOLS.keys()].sort(), every: defaultLimit(this.services.settings) };
  }

  listPersonas(): Promise<persona.Persona[]> {
    return persona.listPersonas(this.services);
  }

  savePersona(content: string, rules: string): Promise<persona.Persona> {
    return persona.savePersona(this.services, content, rules);
  }

  activatePersona(id: string | null): Promise<void> {
    return persona.activatePersona(this.services, id ?? "built-in");
  }

  usage(days: number): Promise<UsageReport> {
    return usageReport(this.services, days);
  }

  quality(days: number): Promise<quality.QualityStats> {
    return quality.qualityStats(this.services, days);
  }

  runs(filters: quality.RunFilters): Promise<quality.RunSummary[]> {
    return quality.recentRuns(this.services, filters);
  }

  run(id: string): Promise<quality.RunDetail> {
    return quality.runDetail(this.services, id);
  }

  audit(): Promise<quality.AuditCheck> {
    return quality.auditCheck(this.services);
  }
}
