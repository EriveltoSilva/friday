"""The system instruction starts with what never changes (agents/context.py), so two
questions share a long identical prefix: what the providers' prompt caches reuse."""

from src.agents.context import build_chat_context


def build(facts, summary):
    return build_chat_context(
        user_name="Ana",
        summary=summary,
        recent=[],
        budget_chars=1000,
        persona="És o BAIO.",
        rules="Nunca dês conselhos de investimento.",
        facts=facts,
        skills=[("abrir-conta", "Quando pedem para abrir conta")],
        project_instructions="Projeto crédito.",
        guidance="\n\nAgentes em segundo plano: só quando pedem.",
    )[0]


def common_start(a: str, b: str) -> str:
    n = next((i for i, (x, y) in enumerate(zip(a, b, strict=False)) if x != y), min(len(a), len(b)))
    return a[:n]


def test_two_questions_share_the_fixed_start():
    one = build(["Trabalha no Lobito"], "")
    two = build(["Prefere respostas curtas"], "Falaram do orçamento.")
    shared = common_start(one, two)
    for fixed in [
        "És o BAIO.",
        "investimento",
        "Tens ferramentas",
        "segundo plano",
        "abrir-conta",
        "Projeto crédito.",
    ]:
        assert fixed in shared, fixed
    for changing in ["Lobito", "orçamento"]:
        assert changing not in shared, changing
    # the date changes every day: after everything fixed
    assert one.index("Projeto crédito.") < one.index("Hoje é") < one.index("Lobito")
