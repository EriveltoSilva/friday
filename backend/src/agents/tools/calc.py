"""calculator: exact sums for money, interest, instalments and rates, never done "in the
head" by the model (which gets digits wrong).

The expression is read as a tree (ast), never run: only numbers, + - * / // % **, brackets
and the functions below; anything else is refused. Every number is a Decimal, so 0.1 + 0.2
is 0.3, and money rounds half up (as banks do), not to even.

    pmt(rate, periods, amount)   the instalment of a loan (rate per period: 12% a year,
                                 monthly, is 0.12 / 12)
    fv(rate, periods, amount)    what an amount becomes with compound interest
    round(x, places)             half up; abs, min, max, sqrt
"""

import ast
import decimal
from collections.abc import Callable
from decimal import ROUND_HALF_UP, Decimal

from src.agents.enums import Risk
from src.agents.tools import Tool, ToolContext

MAX_CHARS = 500
MAX_EXPONENT = 1000
CONTEXT = decimal.Context(
    prec=34,
    rounding=ROUND_HALF_UP,
    Emax=999_999,
    Emin=-999_999,
    traps=[decimal.Overflow, decimal.InvalidOperation, decimal.DivisionByZero],
)


class CalcError(Exception):
    """Said to the model as the tool's error."""


def _round(x: Decimal, places: Decimal = Decimal(0)) -> Decimal:
    if places != places.to_integral_value() or not 0 <= places <= 20:
        raise CalcError("round(x, casas): casas é um número inteiro de 0 a 20")
    return x.quantize(Decimal(1).scaleb(-int(places)), rounding=ROUND_HALF_UP)


def _pmt(rate: Decimal, periods: Decimal, amount: Decimal) -> Decimal:
    if periods <= 0:
        raise CalcError("pmt: o número de períodos tem de ser positivo")
    if rate == 0:
        return amount / periods
    return amount * rate / (1 - (1 + rate) ** -periods)


def _fv(rate: Decimal, periods: Decimal, amount: Decimal) -> Decimal:
    return amount * (1 + rate) ** periods


def _sqrt(x: Decimal) -> Decimal:
    if x < 0:
        raise CalcError("sqrt de um número negativo")
    return x.sqrt()


FUNCTIONS: dict[str, Callable[..., Decimal]] = {
    "round": _round,
    "abs": abs,
    "min": min,
    "max": max,
    "sqrt": _sqrt,
    "pmt": _pmt,
    "fv": _fv,
}
BINARY = {
    ast.Add: lambda a, b: a + b,
    ast.Sub: lambda a, b: a - b,
    ast.Mult: lambda a, b: a * b,
    ast.Div: lambda a, b: a / b,
    ast.FloorDiv: lambda a, b: a // b,
    ast.Mod: lambda a, b: a % b,
}


def _power(base: Decimal, exponent: Decimal) -> Decimal:
    if abs(exponent) > MAX_EXPONENT:
        raise CalcError(f"expoente grande demais (máximo {MAX_EXPONENT})")
    return base**exponent


def _value(node: ast.AST) -> Decimal:
    if isinstance(node, ast.Constant) and type(node.value) in (int, float):
        return Decimal(str(node.value))
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        v = _value(node.operand)
        return -v if isinstance(node.op, ast.USub) else v
    if isinstance(node, ast.BinOp):
        left, right = _value(node.left), _value(node.right)
        if isinstance(node.op, ast.Pow):
            return _power(left, right)
        if type(node.op) in BINARY:
            return BINARY[type(node.op)](left, right)
    if (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id in FUNCTIONS
        and not node.keywords
    ):
        args = [_value(a) for a in node.args]
        try:
            return FUNCTIONS[node.func.id](*args)
        except TypeError as e:
            raise CalcError(f"{node.func.id}: argumentos errados") from e
    raise CalcError(
        "só aceito números, + - * / // % **, parênteses e as funções " + ", ".join(FUNCTIONS)
    )


def evaluate(expression: str) -> Decimal:
    if len(expression) > MAX_CHARS:
        raise CalcError(f"expressão longa demais (máximo {MAX_CHARS} caracteres)")
    try:
        tree = ast.parse(expression.strip(), mode="eval")
    except SyntaxError as e:
        raise CalcError("não percebi a expressão (usa ponto para as casas decimais)") from e
    with decimal.localcontext(CONTEXT):
        try:
            return +_value(tree.body)  # unary plus: rounded to the context's precision
        except decimal.DivisionByZero as e:
            raise CalcError("divisão por zero") from e
        except decimal.Overflow as e:
            raise CalcError("o resultado é grande demais") from e
        except decimal.InvalidOperation as e:
            raise CalcError("operação impossível") from e


def _shown(x: Decimal) -> str:
    text = format(x.normalize(), "f")
    return text if "." not in text else text.rstrip("0").rstrip(".")


async def calculator(ctx: ToolContext, args: dict) -> dict:
    expression = str(args.get("expression", ""))
    try:
        result = evaluate(expression)
    except CalcError as e:
        return {"error": str(e)}
    with decimal.localcontext(CONTEXT):
        cents = result.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    return {"expression": expression, "result": _shown(result), "rounded_2": format(cents, "f")}


TOOLS = [
    Tool(
        name="calculator",
        description=(
            "Faz contas exatas (decimais, sem erros de arredondamento). Usa SEMPRE para "
            "dinheiro, juros, prestações, percentagens, câmbios e somas de valores: nunca faças "
            "contas de cabeça. Números com ponto decimal (1234.56). Operações: + - * / // % ** e "
            "parênteses. Funções: round(x, casas) arredonda como os bancos (metade para cima); "
            "abs, min, max, sqrt; pmt(taxa_por_período, períodos, valor) é a prestação de um "
            "empréstimo (12% ao ano, mensal: 0.12/12); fv(taxa, períodos, valor) é o valor "
            "futuro com juros compostos. Percentagem: 15% de 200 é 200 * 15 / 100."
        ),
        parameters={
            "type": "object",
            "properties": {
                "expression": {
                    "type": "string",
                    "description": "a conta, por exemplo round(pmt(0.12/12, 60, 5000000), 2)",
                }
            },
            "required": ["expression"],
        },
        risk=Risk.READ,
        run=calculator,
        label=lambda args: f"Calculei «{str(args.get('expression', ''))[:80]}»",
    ),
]
