import { calculator, evaluate } from "./calc";

const value = (expression: string): string => evaluate(expression).toFixed();

describe("calculator", () => {
  it.each([
    ["0.1 + 0.2", "0.3"],
    ["200 * 15 / 100", "30"],
    ["-2 ** 2", "-4"], // Python's precedence: the power first
    ["2 ** -1", "0.5"],
    ["7 // 2", "3"],
    ["-7 // 2", "-3"], // toward zero, as Python's Decimal
    ["-7 % 3", "-1"],
    ["round(2.675, 2)", "2.68"], // half up, as banks round
    ["max(1, 5, 3) + min(4, 2)", "7"],
    ["sqrt(16)", "4"],
  ])("%s = %s", (expression, expected) => {
    expect(value(expression)).toBe(expected);
  });

  it("gives a loan's instalment and the future value", async () => {
    expect(await calculator(null, { expression: "pmt(0.12/12, 60, 5000000)" })).toMatchObject({ rounded_2: "111222.24" });
    expect(await calculator(null, { expression: "fv(0.1, 2, 1000)" })).toMatchObject({ result: "1210" });
  });

  it.each([
    ["1 / 0", "divisão por zero"],
    ["2 ** 5000", "expoente grande demais"],
    ["__import__('os')", "só aceito números"],
    ["1 +", "não percebi a expressão"],
    ["round(1, 2, 3)", "round: argumentos errados"],
    ["sqrt(-1)", "sqrt de um número negativo"],
  ])("refuses %s", async (expression, error) => {
    expect(String((await calculator(null, { expression })).error)).toContain(error);
  });
});
