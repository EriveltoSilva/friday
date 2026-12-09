/**
 * calculator: exact sums for money, interest, instalments and rates, never done "in the head"
 * by the model (agents/tools/calc.py).
 *
 * The expression is parsed, never run: only numbers, + - * / // % **, brackets and the
 * functions below; anything else is refused. Every number is a decimal (decimal.js, 34 digits),
 * so 0.1 + 0.2 is 0.3, and money rounds half up (as banks do).
 *
 *   pmt(rate, periods, amount)   the instalment of a loan (12% a year, monthly: 0.12 / 12)
 *   fv(rate, periods, amount)    what an amount becomes with compound interest
 *   round(x, places)             half up; abs, min, max, sqrt
 */

import DecimalJs from "decimal.js";

import type { Tool, ToolResult } from "../types";

const Dec = DecimalJs.clone({ precision: 34, rounding: DecimalJs.ROUND_HALF_UP, toExpPos: 9e15, toExpNeg: -9e15 });
type D = InstanceType<typeof Dec>;

const MAX_CHARS = 500;
const MAX_EXPONENT = 1000;

export class CalcError extends Error {}

function roundTo(x: D, places: D = new Dec(0)): D {
  if (!places.isInteger() || places.lt(0) || places.gt(20)) {
    throw new CalcError("round(x, casas): casas é um número inteiro de 0 a 20");
  }
  return x.toDecimalPlaces(places.toNumber(), DecimalJs.ROUND_HALF_UP);
}

function pmt(rate: D, periods: D, amount: D): D {
  if (periods.lte(0)) throw new CalcError("pmt: o número de períodos tem de ser positivo");
  if (rate.isZero()) return amount.div(periods);
  return amount.mul(rate).div(new Dec(1).sub(rate.add(1).pow(periods.neg())));
}

const FUNCTIONS: Record<string, (...args: D[]) => D> = {
  round: (x, places) => roundTo(x, places),
  abs: (x) => x.abs(),
  min: (...xs) => Dec.min(...xs),
  max: (...xs) => Dec.max(...xs),
  sqrt: (x) => {
    if (x.lt(0)) throw new CalcError("sqrt de um número negativo");
    return x.sqrt();
  },
  pmt: (r, n, a) => pmt(r, n, a),
  fv: (r, n, a) => a.mul(r.add(1).pow(n)),
};
const ARITY: Record<string, [number, number]> = {
  round: [1, 2], abs: [1, 1], min: [1, 50], max: [1, 50], sqrt: [1, 1], pmt: [3, 3], fv: [3, 3],
};

const REFUSED = `só aceito números, + - * / // % **, parênteses e as funções ${Object.keys(FUNCTIONS).join(", ")}`;
const TOKEN = /\s*(\d+(?:\.\d*)?(?:[eE][+-]?\d+)?|\.\d+(?:[eE][+-]?\d+)?|\*\*|\/\/|[-+*/%(),]|[A-Za-z_]\w*)/y;

function tokenize(expression: string): string[] {
  const tokens: string[] = [];
  TOKEN.lastIndex = 0;
  let at = 0;
  while (at < expression.length) {
    if (!expression.slice(at).trim()) break;
    TOKEN.lastIndex = at;
    const m = TOKEN.exec(expression);
    if (!m) throw new CalcError(REFUSED); // a character that is no number, operator or function
    tokens.push(m[1]);
    at = TOKEN.lastIndex;
  }
  return tokens;
}

/** A recursive-descent parser with Python's precedence (-2 ** 2 is -4). */
class Parser {
  private at = 0;

  constructor(private readonly tokens: string[]) {}

  parse(): D {
    const value = this.sum();
    if (this.at < this.tokens.length) throw new CalcError("não percebi a expressão (usa ponto para as casas decimais)");
    return value;
  }

  private peek(): string | undefined {
    return this.tokens[this.at];
  }

  private take(expected?: string): string {
    const token = this.tokens[this.at++];
    if (token === undefined || (expected && token !== expected)) {
      throw new CalcError("não percebi a expressão (usa ponto para as casas decimais)");
    }
    return token;
  }

  private sum(): D {
    let value = this.product();
    while (this.peek() === "+" || this.peek() === "-") {
      value = this.take() === "+" ? value.add(this.product()) : value.sub(this.product());
    }
    return value;
  }

  private product(): D {
    let value = this.unary();
    while (["*", "/", "//", "%"].includes(this.peek() ?? "")) {
      value = binary(this.take(), value, this.unary());
    }
    return value;
  }

  private unary(): D {
    if (this.peek() === "-") return (this.take(), this.unary().neg());
    if (this.peek() === "+") return (this.take(), this.unary());
    return this.power();
  }

  private power(): D {
    const base = this.atom();
    if (this.peek() !== "**") return base;
    this.take();
    const exponent = this.unary();
    if (exponent.abs().gt(MAX_EXPONENT)) throw new CalcError(`expoente grande demais (máximo ${MAX_EXPONENT})`);
    return base.pow(exponent);
  }

  private atom(): D {
    const token = this.take();
    if (token === "(") {
      const value = this.sum();
      this.take(")");
      return value;
    }
    if (/^[\d.]/.test(token)) return new Dec(token);
    if (token in FUNCTIONS) return this.call(token);
    throw new CalcError(REFUSED);
  }

  private call(name: string): D {
    this.take("(");
    const args: D[] = [];
    while (this.peek() !== ")") {
      args.push(this.sum());
      if (this.peek() === ",") this.take();
      else break;
    }
    this.take(")");
    const [low, high] = ARITY[name];
    if (args.length < low || args.length > high) throw new CalcError(`${name}: argumentos errados`);
    return FUNCTIONS[name](...args);
  }
}

function binary(op: string, a: D, b: D): D {
  if (op !== "*" && b.isZero()) throw new CalcError("divisão por zero");
  if (op === "*") return a.mul(b);
  if (op === "/") return a.div(b);
  if (op === "//") return a.divToInt(b); // toward zero, as Python's Decimal
  return a.mod(b); // the sign of the dividend, as Python's Decimal
}

export function evaluate(expression: string): D {
  if (expression.length > MAX_CHARS) throw new CalcError(`expressão longa demais (máximo ${MAX_CHARS} caracteres)`);
  const value = new Parser(tokenize(expression.trim())).parse();
  if (!value.isFinite()) throw new CalcError(value.isNaN() ? "operação impossível" : "o resultado é grande demais");
  return value;
}

function shown(x: D): string {
  const text = x.toFixed();
  return text.includes(".") ? text.replace(/0+$/, "").replace(/\.$/, "") : text;
}

export async function calculator(_ctx: unknown, args: Record<string, unknown>): Promise<ToolResult> {
  const expression = String(args.expression ?? "");
  try {
    const result = evaluate(expression);
    return { expression, result: shown(result), rounded_2: result.toFixed(2, DecimalJs.ROUND_HALF_UP) };
  } catch (e) {
    return { error: e instanceof CalcError ? e.message : "operação impossível" };
  }
}

export const CALC_TOOLS: Tool[] = [
  {
    name: "calculator",
    description:
      "Faz contas exatas (decimais, sem erros de arredondamento). Usa SEMPRE para dinheiro, juros, " +
      "prestações, percentagens, câmbios e somas de valores: nunca faças contas de cabeça. Números com " +
      "ponto decimal (1234.56). Operações: + - * / // % ** e parênteses. Funções: round(x, casas) arredonda " +
      "como os bancos (metade para cima); abs, min, max, sqrt; pmt(taxa_por_período, períodos, valor) é a " +
      "prestação de um empréstimo (12% ao ano, mensal: 0.12/12); fv(taxa, períodos, valor) é o valor futuro " +
      "com juros compostos. Percentagem: 15% de 200 é 200 * 15 / 100.",
    parameters: {
      type: "object",
      properties: {
        expression: { type: "string", description: "a conta, por exemplo round(pmt(0.12/12, 60, 5000000), 2)" },
      },
      required: ["expression"],
    },
    risk: "read",
    run: calculator,
    label: (args) => `Calculei «${String(args.expression ?? "").slice(0, 80)}»`,
  },
];
