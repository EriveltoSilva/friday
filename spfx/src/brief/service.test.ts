import type { BriefSection } from "../api/types";
import { patchUserSettings } from "../identity/settings";
import { FakeGraph } from "../testing/fake-graph";
import { fakeServices } from "../testing/services";
import { remind } from "./reminders";
import { today } from "./service";

/** Today at hh:mm, as Graph gives it with the UTC Prefer header (no Z). */
function graphTime(h: number, m: number, days = 0): string {
  const d = new Date();
  d.setDate(d.getDate() + days);
  d.setHours(h, m, 0, 0);
  return d.toISOString().replace("Z", "");
}

function m365(): FakeGraph {
  return new FakeGraph()
    .on("GET", /^\/me\/calendarView/, {
      value: [
        { id: "E1", subject: "Comité de crédito", start: { dateTime: graphTime(9, 30) }, end: { dateTime: graphTime(10, 30) }, location: { displayName: "Sala 3" } },
        { id: "E2", subject: "Cancelada", isCancelled: true, start: { dateTime: graphTime(11, 0) } },
      ],
    })
    .on("GET", /^\/me\/mailFolders\/inbox\/messages/, {
      value: [
        { id: "M1", subject: "Almoço", from: { emailAddress: { name: "Rui" } }, receivedDateTime: graphTime(7, 0), bodyPreview: "Vamos?" },
        { id: "M2", subject: "Auditoria", importance: "high", from: { emailAddress: { name: "Ana" } }, receivedDateTime: graphTime(7, 30), bodyPreview: "Urgente" },
      ],
    })
    .on("GET", /^\/me\/todo\/lists\?/, { value: [{ id: "L1", displayName: "Tarefas" }] })
    .on("GET", /^\/me\/todo\/lists\/L1\/tasks/, {
      value: [
        { id: "T1", title: "Enviar o relatório", dueDateTime: { dateTime: graphTime(0, 0, -1) } },
        { id: "T2", title: "Para o mês que vem", dueDateTime: { dateTime: graphTime(0, 0, 30) } },
      ],
    });
}

describe("the day's brief", () => {
  it("gathers the day from Microsoft 365, the reminders and the weather, and keeps it", async () => {
    const { services, model } = await fakeServices();
    services.graph = m365();
    model.web["geocoding-api"] = { results: [{ name: "Luanda", country: "Angola", latitude: -8.8, longitude: 13.2 }] };
    model.web["api.open-meteo.com"] = {
      current: { temperature_2m: 29.6, apparent_temperature: 33, weather_code: 2, wind_speed_10m: 12 },
      daily: { time: ["2026-12-09"], weather_code: [61], temperature_2m_min: [24], temperature_2m_max: [31], precipitation_probability_max: [70] },
    };
    const soon = new Date();
    soon.setMinutes(soon.getMinutes() + 30);
    if (soon.getDate() === new Date().getDate()) await remind(services, "Ligar ao Paulo", soon);

    const brief = await today(services);

    const section = (key: string): BriefSection | undefined => brief.sections.find((s) => s.key === key);
    expect(section("agenda")?.items.map((i) => i.title)).toEqual(expect.arrayContaining(["Comité de crédito"]));
    expect(section("agenda")?.items.map((i) => i.title)).not.toContain("Cancelada");
    expect(section("inbox")?.items.map((i) => i.title)).toEqual(["Auditoria", "Almoço"]); // important first
    expect(section("tasks")?.items).toEqual([expect.objectContaining({ title: "Enviar o relatório", when: "atrasada" })]);
    expect(section("weather")?.items[0].title).toBe("Agora em Luanda, Angola: 30 °C, parcialmente nublado");
    expect(section("weather")?.items[1]).toMatchObject({ important: true, detail: "chuva provável (70%)" });
    expect(brief.text).toContain("Comité de crédito"); // put together without a model (the fake's "Título" is no brief)

    // what gathers the day (not /me: the usage meter looks up the department once)
    const gathering = (): number => (services.graph as FakeGraph).calls.filter(([, path]) => !path.startsWith("/me?")).length;
    const calls = gathering();
    const again = await today(services);
    expect(again.id).toBe(brief.id);
    expect(gathering()).toBe(calls); // kept: not gathered again
  });

  it("says once that Microsoft 365 could not be read, and goes on", async () => {
    const { services } = await fakeServices();
    const graph = m365();
    graph.refuse = true;
    services.graph = graph;
    await patchUserSettings(services, { brief: { sections: ["agenda", "inbox", "tasks"], city: "", country: "AO", call_me: "Mia", spoken: true } });

    const brief = await today(services, { refresh: true });

    const errors = brief.sections.filter((s) => s.error);
    expect(errors).toHaveLength(1);
    expect(errors[0].error).toContain("um administrador tem de aprovar as permissões");
    expect(brief.text.startsWith("Bom") || brief.text.startsWith("Boa")).toBe(true);
    expect(brief.text).toContain("Mia");
  });
});
