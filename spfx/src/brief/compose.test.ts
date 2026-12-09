import type { BriefSection } from "../api/types";
import { fakeServices } from "../testing/services";
import { plain, trimSpoken, unsupported, write } from "./compose";

const SECTIONS: BriefSection[] = [
  {
    key: "agenda",
    title: "Agenda de hoje",
    error: "",
    items: [{ id: "data:event:1", title: "Comité de crédito", when: "09:30", who: "", detail: "Sala 3", important: true, action: null }],
  },
  { key: "weather", title: "Tempo", error: "não consegui ler o tempo: o serviço do tempo não respondeu", items: [] },
];
const NOW = new Date(2026, 11, 9, 8, 5);

describe("compose", () => {
  it("finds times and numbers that are not in the facts", () => {
    expect(unsupported("Às 9:30 tens o comité, e às 14:00 outra.", "[x] Comité — 09:30")).toEqual(["14:00"]);
    expect(unsupported("Tens 3 reuniões.", "")).toEqual([]); // small counts are the writer's own
  });

  it("puts the brief together without a model, saying what could not be read", () => {
    const [text, spoken] = plain(SECTIONS, "Maria", NOW);
    expect(text).toContain("Bom dia, Maria.");
    expect(text).toContain("- **Comité de crédito** — 09:30 · Sala 3");
    expect(text).toContain("_Tempo: não consegui ler o tempo");
    expect(spoken).toContain("Agenda de hoje: Comité de crédito às 09:30.");
    expect(spoken.endsWith("Queres detalhe de algum ponto?")).toBe(true);
  });

  it("says a quiet day in one line", () => {
    expect(plain([], "Maria", NOW, "evening")[0]).toBe("Bom dia, Maria. Nada fica para amanhã.");
  });

  it("uses the model's words only when every number is in the facts", async () => {
    const { services, model } = await fakeServices();
    model.small.push(
      "ESCRITO:\nBom dia, Maria. Às 10:00 tens o comité.\nFALADO:\nBom dia. Às dez o comité.",
      "ESCRITO:\nBom dia, Maria. Às 09:30 tens o comité de crédito.\nFALADO:\nBom dia, Maria. Às nove e meia, o comité.",
    );
    const out = await write(services, SECTIONS, "Maria", NOW);
    expect(out.text).toBe("Bom dia, Maria. Às 09:30 tens o comité de crédito.");
    expect(out.model).toBe(services.settings.defaultModel);
    expect(model.requests[1].messages[0].content).toContain("não estão nos factos: 10:00");
  });

  it("falls back to the plain brief when the model keeps inventing", async () => {
    const { services, model } = await fakeServices();
    model.small.push("ESCRITO:\nÀs 11:00.\nFALADO:\nÀs 11:00.", "ESCRITO:\nÀs 11:00.\nFALADO:\nÀs 11:00.");
    const out = await write(services, SECTIONS, "Maria", NOW);
    expect(out.model).toBe("");
    expect(out.text).toContain("Comité de crédito");
  });

  it("cuts the spoken form at a sentence", () => {
    expect(trimSpoken("Um dois. Três quatro cinco. Seis.", 4)).toBe("Um dois.");
  });
});
