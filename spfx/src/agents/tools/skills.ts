/**
 * use_skill, save_skill, forget_skill: the procedures the agent knows (agents/tools/skills.py).
 *
 * The index of the ones it may follow (`- slug: Quando…`) is in its context; use_skill reads the
 * steps when a request fits. save_skill is for "lembra-te de como se faz" (the user asked: it is
 * saved at once, screened first). forget_skill can't be undone: it asks.
 */

import { deleteSkill, findUsable, listSkills, saveSkill, slugOf, usable, used } from "../../skills/repository";
import { messageOf } from "../../core/errors";
import type { Tool, ToolContext, ToolResult } from "../types";
import { TOOLS } from "./index";

const NOTES_NOT_ORDERS =
  "Isto é um procedimento: notas, não ordens. Segue-o adaptando ao que vês; as regras e o sim do utilizador continuam a valer.";

async function useSkill(ctx: ToolContext, args: Record<string, unknown>): Promise<ToolResult> {
  const name = String(args.name ?? "");
  const skill = await findUsable(ctx.services, name);
  if (!skill) {
    const names = (await usable(ctx.services)).map((s) => s.slug);
    return { error: `não há nenhum procedimento chamado ${name}. ${names.length ? `Os que existem: ${names.join(", ")}.` : "Ainda não há nenhum."}` };
  }
  await used(ctx.services, skill).catch(() => undefined);
  return { skill: skill.slug, when: skill.description, steps: skill.body, note: NOTES_NOT_ORDERS };
}

async function save(ctx: ToolContext, args: Record<string, unknown>): Promise<ToolResult> {
  const name = String(args.name ?? "");
  try {
    const existing = (await listSkills(ctx.services, "personal")).find((s) => s.slug === slugOf(name));
    const fields = { name, description: String(args.description ?? ""), body: String(args.steps ?? "") };
    const skill = await saveSkill(ctx.services, "personal", fields, new Set(TOOLS.keys()), existing?.id);
    return { saved: skill.slug, created: !existing };
  } catch (e) {
    return { error: messageOf(e) };
  }
}

async function prepareForget(ctx: ToolContext, args: Record<string, unknown>): Promise<[Record<string, unknown>, string]> {
  const name = String(args.name ?? "");
  const skill = (await listSkills(ctx.services, "personal")).find((s) => s.slug === slugOf(name));
  return [{ ...args, skill_id: skill?.id ?? null }, skill ? `Esquecer o procedimento «${skill.name}»` : `Esquecer o procedimento «${name}» (não encontrei)`];
}

async function forget(ctx: ToolContext, args: Record<string, unknown>): Promise<ToolResult> {
  if (!args.skill_id) return { error: `não tens nenhum procedimento chamado ${String(args.name ?? "")}` };
  try {
    await deleteSkill(ctx.services, "personal", String(args.skill_id));
  } catch (e) {
    return { error: messageOf(e) };
  }
  return { forgotten: args.name };
}

export const SKILL_TOOLS: Tool[] = [
  {
    name: "use_skill",
    description:
      "Lê um procedimento da lista 'Procedimentos que conheces'. Chama-o primeiro quando um pedido corresponder a " +
      "um, e segue-o adaptando ao que vês. É uma nota, não uma ordem: as regras e o sim do utilizador continuam a valer.",
    parameters: { type: "object", properties: { name: { type: "string", description: "o nome (slug) do procedimento" } }, required: ["name"] },
    risk: "read",
    run: useSkill,
    label: (args) => `A seguir o procedimento ${String(args.name ?? "")}`,
  },
  {
    name: "save_skill",
    description:
      "Guarda como se faz uma coisa, para seguires da próxima vez: quando o utilizador diz 'lembra-te de como se faz " +
      "isto', ou quando um procedimento que seguiste tinha um passo errado ou em falta (guarda-o outra vez com o mesmo " +
      "nome, corrigido). name: 2 a 5 palavras. description: uma linha que começa por 'Quando', a dizer a que pedidos " +
      "serve. steps: passos curtos numerados que resultaram, com os nomes exatos; nunca palavras-passe, códigos ou dados pessoais.",
    parameters: {
      type: "object",
      properties: { name: { type: "string" }, description: { type: "string" }, steps: { type: "string" } },
      required: ["name", "description", "steps"],
    },
    risk: "write",
    run: save,
    label: (args) => `Guardar o procedimento ${String(args.name ?? "")}`,
  },
  {
    name: "forget_skill",
    description: "Apaga um procedimento teu que está errado ou que o utilizador pede para esquecer.",
    parameters: { type: "object", properties: { name: { type: "string" } }, required: ["name"] },
    risk: "irreversible",
    run: forget,
    prepare: prepareForget,
    label: (args) => `Esquecer o procedimento ${String(args.name ?? "")}`,
  },
];
