/**
 * The settings: the backend's core/config.py, read from SharePoint instead of a .env.
 *
 * Where each value comes from, first found wins:
 *   1. the tenant properties (the app catalog's "storage entities": SharePoint's environment
 *      variables), set by a SharePoint administrator:
 *        Set-PnPStorageEntity -Key BAIO_DEEPSEEK_API_KEY -Value "sk-..."
 *   2. the BaioConfig list of the BAIO site (Title = the name, Value = the value), for those
 *      who can't use tenant properties;
 *   3. the defaults below.
 *
 *   BAIO_DEEPSEEK_API_KEY   the DeepSeek key (readable by every user of the intranet)
 *   BAIO_DEEPSEEK_URL       https://api.deepseek.com
 *   BAIO_DEFAULT_MODEL      the model new conversations use
 *   BAIO_MODELS             the models offered, as JSON: [{"id","name","description","provider"}]
 *   BAIO_SETTINGS           any other value below, as JSON: {"agentMaxSteps": 10}
 *                           e.g. the prices: {"modelPrices": {"deepseek-flash": [0.27, 1.1]}}
 *                           (USD per million tokens in, out) and the monthly budgets:
 *                           {"usageUserBudget": 20, "usageDepartmentBudgets": {"DSI": 300}}
 */

import { CONFIG_LIST } from "./lists";
import type { SpRest } from "./sharepoint";

/** A model a conversation can use; `provider` says how to call it (agents/providers). */
export interface ModelInfo {
  id: string;
  name: string;
  description: string;
  provider: string;
}

export interface Settings {
  deepseekKey: string;
  deepseekUrl: string;
  defaultModel: string;
  models: ModelInfo[];
  // limits of one run of the agent (one answer, tools included): agents/loop.ts
  agentMaxSteps: number;
  agentMaxSeconds: number;
  agentMaxTokens: number;
  agentStallSeconds: number;
  agentStepsChars: number; // tool rounds sent to the model: above this, old results are summarised
  // how much of a conversation the model gets per answer
  chatContextChars: number;
  chatFoldAfter: number; // more unsummarised messages than this: fold the old ones
  chatKeepRecent: number; // ...keeping this many as they are
  memoryEnabled: boolean;
  memoryContextChars: number; // facts sent with each question
  toolRatePerMinute: number; // 0: no limit
  toolRatePerHour: number;
  // what the models cost (USD per million tokens [in, out]; a model without a price costs 0)
  modelPrices: Record<string, [number, number]>;
  usageUserBudget: number; // USD a month per person (0: none); a warning at 80%, not a block
  usageDepartmentBudgets: Record<string, number>;
}

export const DEFAULT_MODELS: ModelInfo[] = [
  { id: "deepseek-flash", name: "DeepSeek Flash", description: "Rápido, para o dia a dia", provider: "deepseek" },
  { id: "deepseek-v4-pro", name: "DeepSeek V4 Pro", description: "Mais capaz, mais lento", provider: "deepseek" },
];

export const DEFAULT_SETTINGS: Settings = {
  deepseekKey: "",
  deepseekUrl: "https://api.deepseek.com",
  defaultModel: "deepseek-flash",
  models: DEFAULT_MODELS,
  agentMaxSteps: 8,
  agentMaxSeconds: 180,
  agentMaxTokens: 200_000,
  agentStallSeconds: 120,
  agentStepsChars: 100_000,
  chatContextChars: 60_000,
  chatFoldAfter: 40,
  chatKeepRecent: 20,
  memoryEnabled: true,
  memoryContextChars: 2_000,
  toolRatePerMinute: 30,
  toolRatePerHour: 600,
  modelPrices: {},
  usageUserBudget: 0,
  usageDepartmentBudgets: {},
};

const NAMES = ["BAIO_DEEPSEEK_API_KEY", "BAIO_DEEPSEEK_URL", "BAIO_DEFAULT_MODEL", "BAIO_MODELS", "BAIO_SETTINGS"];

/** Read the settings once, at start: tenant properties, then the config list, then defaults. */
export async function loadSettings(sp: SpRest): Promise<Settings> {
  const [tenant, listed] = await Promise.all([readTenantProperties(sp), readConfigList(sp)]);
  const value = (name: string): string => tenant[name] || listed[name] || "";
  return buildSettings(value);
}

/** The settings from a name → value lookup ("" = not set). Pure: tested on its own. */
export function buildSettings(value: (name: string) => string): Settings {
  const overrides = parseJson<Partial<Settings>>(value("BAIO_SETTINGS"), {});
  const models = parseJson<ModelInfo[]>(value("BAIO_MODELS"), DEFAULT_MODELS);
  return {
    ...DEFAULT_SETTINGS,
    ...overrides,
    deepseekKey: value("BAIO_DEEPSEEK_API_KEY"),
    deepseekUrl: value("BAIO_DEEPSEEK_URL") || DEFAULT_SETTINGS.deepseekUrl,
    defaultModel: value("BAIO_DEFAULT_MODEL") || overrides.defaultModel || DEFAULT_SETTINGS.defaultModel,
    models: Array.isArray(models) && models.length ? models : DEFAULT_MODELS,
  };
}

function parseJson<T>(raw: string, fallback: T): T {
  if (!raw) return fallback;
  try {
    return JSON.parse(raw) as T;
  } catch {
    console.warn(JSON.stringify({ msg: "BAIO: valor de configuração não é JSON", value: raw.slice(0, 80) }));
    return fallback;
  }
}

/** GET /_api/web/GetStorageEntity('KEY'), on any site of the tenant: { Value } or null. */
async function readTenantProperties(sp: SpRest): Promise<Record<string, string>> {
  const found: Record<string, string> = {};
  await Promise.all(
    NAMES.map(async (name) => {
      try {
        const entity = await sp.get<{ Value?: string | null }>(`/_api/web/GetStorageEntity('${name}')`);
        if (entity?.Value) found[name] = entity.Value;
      } catch {
        /* not set, or no app catalog: the list or the defaults */
      }
    }),
  );
  return found;
}

async function readConfigList(sp: SpRest): Promise<Record<string, string>> {
  try {
    const res = await sp.get<{ value: { Title: string; Value: string | null }[] }>(
      `${sp.list(CONFIG_LIST)}/items?$select=Title,Value&$top=500`,
    );
    return Object.fromEntries(res.value.map((i) => [i.Title, i.Value ?? ""]));
  } catch {
    return {}; // no list yet: it is made on the first run (core/lists.ts)
  }
}
