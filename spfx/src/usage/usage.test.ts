// What the models cost: each call counted in one line per person, day and model, and the
// report with its budgets.

import { createChat } from "../chats/chat-service";
import { DEFAULT_SETTINGS as DEFAULTS } from "../core/config";
import { ask } from "../chats/answer-service";
import { masked } from "../core/last-error";
import { USAGE_LIST } from "../core/lists";
import { collect, fakeServices } from "../testing/services";
import { costOf, dayNum, recordUsage, type UsageLine } from "./meter";
import { buildReport, usageReport } from "./report";

const PRICES = { modelPrices: { "deepseek-flash": [0.5, 2] as [number, number] } };

describe("usage", () => {
  it("adds every call of a day to the same line, with its cost", async () => {
    const { services, site } = await fakeServices([], PRICES);
    const now = new Date(2026, 11, 9, 10);
    const call = { model: "deepseek-flash", tokensIn: 1_000_000, tokensOut: 500_000, ms: 800, firstMs: 200, ok: true };

    await recordUsage(services, call, now);
    await recordUsage(services, { ...call, firstMs: null, ok: false }, now);

    const lines = site.items(USAGE_LIST);
    expect(lines).toHaveLength(1);
    expect(lines[0]).toMatchObject({ DayNum: 20261209, Calls: 2, Errors: 1, TokensIn: 2_000_000, Cost: 3, Streams: 1, FirstMs: 200 });
    expect(costOf(services.settings, "other", 1000, 1000)).toBe(0);
  });

  it("counts the answer and the title of a conversation", async () => {
    const { services, site } = await fakeServices([{ text: "Olá!" }], PRICES);
    const chat = await createChat(services);
    await collect(ask(services, chat.id, "Olá"));
    await new Promise((resolve) => setTimeout(resolve, 0)); // the write runs after the answer
    const [line] = site.items(USAGE_LIST);
    expect(line).toMatchObject({ Model: "deepseek-flash", Calls: 2, Errors: 0 });
  });

  it("groups by department, person, model and day, and warns near a budget", () => {
    const { settings } = { settings: { ...DEFAULTS, usageUserBudget: 10, usageDepartmentBudgets: { DSI: 100 } } };
    const line = (day: number, who: number, cost: number): UsageLine => ({
      Id: day + who, Created: "", Modified: "", Title: `P${who}`, DayNum: day, Model: "deepseek-flash", Department: "DSI",
      Calls: 1, Errors: 0, TokensIn: 10, TokensOut: 5, Cost: cost, Ms: 1000, FirstMs: 300, Streams: 1, AuthorId: who,
    });
    const report = buildReport(settings, [line(20261201, 1, 4), line(20261209, 1, 5), line(20261209, 2, 1), line(20261101, 2, 50)], 7, new Date(2026, 11, 9));

    expect(report.total).toMatchObject({ calls: 2, cost: 6 }); // the last 7 days
    expect(report.by_user.map((r) => [r.label, r.cost, r.month_cost, r.over])).toEqual([
      ["P1", 5, 9, "near"],
      ["P2", 1, 1, ""],
    ]);
    expect(report.by_day.map((r) => r.label)).toEqual(["2026-12-09"]);
    expect(report.warnings).toEqual(["Quem usa: P1: 9 USD este mês, perto do orçamento de 10 USD"]);
    expect(report.by_model[0]).toMatchObject({ ms: 1000, first_ms: 300 });
  });

  it("reads the lines since the start of the month for the report", async () => {
    const { services } = await fakeServices([], PRICES);
    await recordUsage(services, { model: "deepseek-flash", tokensIn: 10, tokensOut: 10, ms: 1, firstMs: null, ok: true }, new Date(2026, 11, 9));
    const report = await usageReport(services, 30, new Date(2026, 11, 9));
    expect(report.by_user).toHaveLength(1);
    expect(dayNum(new Date(2026, 0, 5))).toBe(20260105);
  });
});

describe("last error", () => {
  it("hides keys, emails and account numbers", () => {
    expect(masked("chave sk-abcdef123456 de ana@banco.ao, conta 0040 0000 1234 5678 9")).toBe("chave [chave] de [email], conta [número]");
  });
});

