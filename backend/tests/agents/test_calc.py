"""calculator (agents/tools/calc.py): exact, banking rounding, and nothing but sums."""

import pytest

from src.agents.tools import TOOLS
from src.agents.tools.calc import CalcError, evaluate


async def calc(expression: str) -> dict:
    return await TOOLS["calculator"].run(None, {"expression": expression})


@pytest.mark.parametrize(
    ("expression", "result"),
    [
        ("0.1 + 0.2", "0.3"),
        ("200 * 15 / 100", "30"),
        ("(1500000 - 250000) * 1.14", "1425000"),
        ("2 ** 10", "1024"),
        ("-3 + +5", "2"),
        ("17 // 5 + 17 % 5", "5"),
        ("round(2.675, 2)", "2.68"),  # half up, as banks do (floats give 2.67)
        ("round(2.5)", "3"),
        ("abs(-4) + max(1, 7, 3) - min(2, 9)", "9"),
        ("sqrt(144)", "12"),
        ("round(pmt(0.12 / 12, 60, 5000000), 2)", "111222.24"),  # 5 M at 12% a year, 5 years
        ("pmt(0, 10, 1000)", "100"),
        ("round(fv(0.05, 3, 1000), 2)", "1157.63"),
        ("1e3 + 1", "1001"),
    ],
)
async def test_sums(expression, result):
    got = await calc(expression)
    assert got["result"] == result, got


async def test_two_places_for_money():
    assert (await calc("10 / 3"))["rounded_2"] == "3.33"
    assert (await calc("1 / 8"))["rounded_2"] == "0.13"


@pytest.mark.parametrize(
    ("expression", "why"),
    [
        ("__import__('os').system('ls')", "só aceito"),
        ("open('/etc/passwd')", "só aceito"),
        ("x + 1", "só aceito"),
        ("[1, 2]", "só aceito"),
        ("'a' * 3", "só aceito"),
        ("round(x=1)", "só aceito"),
        ("2 ** 100000", "expoente"),
        ("9 ** 9 ** 9", "expoente"),
        ("1 / 0", "divisão por zero"),
        ("sqrt(-1)", "negativo"),
        ("round(1.5, 0.5)", "casas"),
        ("pmt(0.01, 0, 100)", "períodos"),
        ("max()", "argumentos"),
        ("1,5 + 2", "só aceito"),  # a tuple: decimals take a dot
        ("2 +", "não percebi"),
        ("1" * 600, "longa demais"),
    ],
)
async def test_refused(expression, why):
    got = await calc(expression)
    assert why in got["error"], got


def test_too_big():
    with pytest.raises(CalcError, match="grande demais"):
        evaluate("(10 ** 1000) ** 1000")


def test_it_is_a_read_tool_for_voice_too():
    tool = TOOLS["calculator"]
    assert tool.risk == "read" and tool.voice
    assert tool.say({"expression": "1 + 1"}) == "Calculei «1 + 1»"
