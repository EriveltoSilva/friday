import { angola, easter, isoDay } from "./holidays";

describe("holidays", () => {
  it("finds Easter", () => {
    expect(isoDay(easter(2026))).toBe("2026-04-05");
    expect(isoDay(easter(2025))).toBe("2025-04-20");
  });

  it("knows Angola's, the moving ones included", () => {
    const days = Object.fromEntries(angola(2026).map((h) => [h.date, h.name]));
    expect(days["2026-02-17"]).toBe("Carnaval");
    expect(days["2026-04-03"]).toBe("Sexta-Feira Santa");
    expect(days["2026-11-11"]).toBe("Dia da Independência Nacional");
  });
});
