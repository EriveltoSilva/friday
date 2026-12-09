/**
 * Services for tests: a fake SharePoint with the lists made, the default settings with a key,
 * and a scripted model.
 *
 *   const { services, site, model } = await fakeServices([{ text: "Olá!" }]);
 */

import { DEFAULT_SETTINGS, type Settings } from "../core/config";
import type { Services } from "../core/context";
import { ensureLists } from "../core/lists";
import { SpRest } from "../core/sharepoint";
import { FakeModel, type ScriptedTurn } from "./fake-model";
import { FakeSharePoint } from "./fake-sharepoint";

export async function fakeServices(
  turns: ScriptedTurn[] = [],
  settings: Partial<Settings> = {},
): Promise<{ services: Services; site: FakeSharePoint; model: FakeModel }> {
  const site = new FakeSharePoint();
  const sp = new SpRest(site, {}, FakeSharePoint.URL);
  await ensureLists(sp);
  const model = new FakeModel(turns);
  const services: Services = {
    sp,
    settings: { ...DEFAULT_SETTINGS, deepseekKey: "sk-teste", memoryEnabled: false, ...settings },
    user: { spId: site.userId, login: "maria.silva", email: "maria.silva@banco.ao", name: site.userName, isAdmin: true },
    fetch: model.fetch,
    graph: null,
  };
  return { services, site, model };
}

/** Every event of an answer, in order. */
export async function collect<T>(events: AsyncGenerator<T>): Promise<T[]> {
  const out: T[] = [];
  for await (const e of events) out.push(e);
  return out;
}
