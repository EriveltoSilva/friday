import { decision } from "./voice";

describe("decision", () => {
  it("hears a yes", () => {
    for (const said of ["Sim", "eu aprovo", "Confirmo.", "pode avançar", "está bem", "ok"]) expect(decision(said)).toBe(true);
  });

  it("hears a no", () => {
    for (const said of ["não", "Eu nego", "cancela isso", "espera", "recuso"]) expect(decision(said)).toBe(false);
  });

  it("asks again when it is not clear", () => {
    for (const said of ["", "qual é a previsão do tempo", "sim, não", "não sei, talvez sim", "simples"]) {
      expect(decision(said)).toBeNull();
    }
  });
});
