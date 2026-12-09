/**
 * Which model answers, and how to call it. Every provider speaks the OpenAI shape
 * (openai-compat.ts); what changes is the address and how it is authenticated:
 *
 *   deepseek   settings.deepseekUrl, with the key from SharePoint (development and tests)
 *   foundry    MS Foundry, later: its URL and an Entra token (AadTokenProvider), no key
 *
 * The models offered come from settings.models (BAIO_MODELS), each naming its provider.
 */

import type { ModelInfo, Settings } from "../../core/config";
import type { Services } from "../../core/context";
import { notConfigured } from "../../core/errors";
import type { Endpoint } from "./openai-compat";

/** A model as the composer lists it: only `available` ones can be chosen. */
export interface ModelChoice {
  id: string;
  name: string;
  description: string;
  available: boolean;
  default: boolean;
}

/** The setting each provider needs before it can answer ("" = ready). */
function missing(settings: Settings, provider: string): string {
  if (provider === "deepseek") return settings.deepseekKey ? "" : "BAIO_DEEPSEEK_API_KEY";
  return `o fornecedor «${provider}»`;
}

function infoOf(settings: Settings, model: string): ModelInfo | undefined {
  return settings.models.find((m) => m.id === model);
}

export function hasKey(settings: Settings, model: string): boolean {
  const info = infoOf(settings, model);
  return !!info && !missing(settings, info.provider);
}

/** The models offered here, the default first, then those that can run. */
export function offered(settings: Settings): ModelChoice[] {
  const list = settings.models.map((m) => ({
    id: m.id,
    name: m.name,
    description: m.description,
    available: !missing(settings, m.provider),
    default: m.id === settings.defaultModel,
  }));
  return list.sort((a, b) => Number(b.default) - Number(a.default) || Number(b.available) - Number(a.available));
}

/** The model a conversation uses: its own if it can still run here, else the default. */
export function resolveModel(settings: Settings, requested: string | null): string {
  return requested && hasKey(settings, requested) ? requested : settings.defaultModel;
}

/** How to call `model` (it must be one of settings.models with what it needs). */
export function endpointFor(services: Services, model: string): Endpoint {
  const { settings } = services;
  const info = infoOf(settings, model) ?? { id: model, name: model, description: "", provider: "deepseek" };
  const need = missing(settings, info.provider);
  if (need) throw notConfigured(`falta ${need} nas definições do SharePoint (tenant properties ou BaioConfig)`);
  return {
    url: settings.deepseekUrl,
    headers: async () => ({ Authorization: `Bearer ${settings.deepseekKey}` }),
    fetch: services.fetch,
  };
}

/** A friendly name for messages ("DeepSeek Flash"). */
export function modelLabel(settings: Settings, model: string): string {
  return infoOf(settings, model)?.name ?? model;
}
