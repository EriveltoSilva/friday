import { FakeSharePoint } from "../testing/fake-sharepoint";
import { buildSettings, DEFAULT_MODELS, loadSettings } from "./config";
import { addItem } from "./items";
import { CONFIG_LIST, ensureLists, fieldXml } from "./lists";
import { SpRest } from "./sharepoint";

describe("settings", () => {
  it("takes the defaults when nothing is set", () => {
    const s = buildSettings(() => "");
    expect(s.deepseekUrl).toBe("https://api.deepseek.com");
    expect(s.models).toEqual(DEFAULT_MODELS);
  });

  it("reads overrides as JSON and ignores a broken one", () => {
    const values: Record<string, string> = { BAIO_SETTINGS: '{"agentMaxSteps": 12}', BAIO_MODELS: "[não é json" };
    const s = buildSettings((name) => values[name] ?? "");
    expect(s.agentMaxSteps).toBe(12);
    expect(s.models).toEqual(DEFAULT_MODELS);
  });

  it("prefers the tenant property over the BaioConfig list", async () => {
    const site = new FakeSharePoint();
    const sp = new SpRest(site, {}, FakeSharePoint.URL);
    await ensureLists(sp);
    await addItem(sp, CONFIG_LIST, { Title: "BAIO_DEEPSEEK_API_KEY", Value: "sk-da-lista" });
    await addItem(sp, CONFIG_LIST, { Title: "BAIO_DEFAULT_MODEL", Value: "deepseek-v4-pro" });
    site.storage.BAIO_DEEPSEEK_API_KEY = "sk-do-tenant";

    const s = await loadSettings(sp);

    expect(s.deepseekKey).toBe("sk-do-tenant");
    expect(s.defaultModel).toBe("deepseek-v4-pro");
  });
});

describe("lists", () => {
  it("tells a user who can't make the lists who can", async () => {
    const site = new FakeSharePoint();
    site.canManage = false;
    await expect(ensureLists(new SpRest(site, {}, FakeSharePoint.URL))).rejects.toThrow("Pede a um dono do site");
  });

  it("writes plain-text, indexed columns", () => {
    expect(fieldXml({ name: "ChatId", type: "Number", indexed: true })).toContain('Indexed="TRUE"');
    expect(fieldXml({ name: "Content", type: "Note" })).toContain('RichText="FALSE"');
  });
});
