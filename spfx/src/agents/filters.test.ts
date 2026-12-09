import { TurnFilter } from "./filters";

/** Push the text in pieces of `size`, then flush: what the user would see. */
function through(filter: TurnFilter, text: string, size = 3): string {
  let out = "";
  for (let i = 0; i < text.length; i += size) out += filter.push(text.slice(i, i + size));
  return out + filter.flush();
}

describe("TurnFilter", () => {
  it("drops reasoning in tags, even split across pieces", () => {
    expect(through(new TurnFilter(), "<think>vou somar</think>A soma é 4.")).toBe("A soma é 4.");
  });

  it("drops a tool call written out as a line", () => {
    expect(through(new TurnFilter(), 'Vejo já.\n[called calculator {"expression":"1+1"}]\nDá 2.')).toBe("Vejo já.\nDá 2.");
  });

  it("drops a planning paragraph under a bold -ing heading", () => {
    const text = "**Calculating the total**\n\nI need to add the values.\n\nO total é 10.";
    expect(through(new TurnFilter(), text)).toBe("O total é 10.");
  });

  it("drops a turn that only repeats the one before", () => {
    expect(through(new TurnFilter("O total é 10."), "O total é 10.")).toBe("");
    expect(through(new TurnFilter("O total é 10."), "O total é 10. E mais nada.")).toBe("O total é 10. E mais nada.");
  });

  it("lets ordinary text through as it comes", () => {
    const f = new TurnFilter();
    expect(f.push("Olá, ")).toBe("Olá, ");
    expect(f.push("Maria.")).toBe("Maria.");
  });
});
