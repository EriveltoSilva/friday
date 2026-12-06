"""What the model streams but the user never sees (agents/filters.py)."""

import pytest

from src.agents.filters import TurnFilter


def run(pieces: list[str], previous: str = "") -> str:
    f = TurnFilter(previous)
    return "".join(f.push(p) for p in pieces) + f.flush()


@pytest.mark.parametrize(
    ("pieces", "previous", "shown"),
    [
        (["Olá <th", "ink>a pensar</thi", "nk>mundo"], "", "Olá mundo"),
        (["<thought>x</thought>Sim."], "", "Sim."),
        (["<think>nunca acaba"], "", ""),
        (["a <", "b"], "", "a <b"),
        (["Antes\n[called sea", "rch_history {}]\nDepois"], "", "Antes\nDepois"),
        (["Tool", " use: x\nok"], "", "ok"),
        (["print(default_api.forget(id=1))\nFeito."], "", "Feito."),
        (["Tool", " time"], "", "Tool time"),
        (["[called x]"], "", ""),
        (["**Planning the answer**\n\nI will look", "it up.\n\nSão 42."], "", "São 42."),
        (["**Resumo**\n\n- a"], "", "**Resumo**\n\n- a"),
        (
            ["**Morning Briefing**\n\nTens 3 reuniões."],
            "",
            "**Morning Briefing**\n\nTens 3 reuniões.",
        ),
        (["**Checking**\n\nI am"], "", "**Checking**\n\nI am"),  # no answer after it: let out
        (["**negrito** no meio"], "", "**negrito** no meio"),
        (["*", "*Titulo\nx"], "", "**Titulo\nx"),
        (["   "], "", "   "),
        (["a*b"], "", "a*b"),
        (["Olá, ", "Ana."], "Olá, Ana.", ""),  # the same turn again
        (["Olá, ", "Ana. E mais"], "Olá, Ana.", "Olá, Ana. E mais"),
        (["Outra coisa"], "Olá, Ana.", "Outra coisa"),
        (["Olá,"], "Olá, Ana.", "Olá,"),  # only part of it: kept
    ],
)
def test_filter(pieces, previous, shown):
    assert run(pieces, previous) == shown


def test_a_long_planning_paragraph_is_let_out():
    body = "I " + "x" * 4100
    assert run([f"**Thinking**\n\n{body}"]) == f"**Thinking**\n\n{body}"


def test_a_long_heading_is_let_out():
    text = "**" + "a" * 130
    assert run([text]) == text
