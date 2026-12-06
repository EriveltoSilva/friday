"""A long run's context kept small (agents/compact.py)."""

from src.agents import compact, runtime
from src.agents.loop import new_state
from src.core.config import Settings


def tool(i: int, result: dict, name: str = "web_fetch") -> list[dict]:
    call = {"id": f"c{i}", "name": name, "args": {"i": i}}
    return [
        {"role": "model", "text": "", "tool_calls": [call]},
        {"role": "tool", "id": f"c{i}", "name": name, "result": result},
    ]


def results(steps: list[dict]) -> list[dict]:
    return [s["result"] for s in steps if s["role"] == "tool"]


def test_old_results_are_cut_the_latest_kept():
    steps = [x for i in range(6) for x in tool(i, {"text": "x" * 5000, "n": i})]
    sent = results(compact.trim(steps))
    assert all(
        "resultado_encurtado" in r and len(r["resultado_encurtado"]) == compact.CUT + 1
        for r in sent[:2]
    )
    assert sent[2:] == [{"text": "x" * 5000, "n": i} for i in range(2, 6)]  # KEEP_FULL
    assert results(steps)[0] == {"text": "x" * 5000, "n": 0}  # the saved steps never change
    small = [x for i in range(6) for x in tool(i, {"n": i})]
    assert compact.trim(small) == small


def test_a_repeated_result_is_only_pointed_at():
    steps = tool(0, {"same": 1}) + tool(1, {"other": 2}) + tool(2, {"same": 1})
    sent = results(compact.trim(steps))
    assert "_repetido" in sent[0] and sent[1] == {"other": 2} and sent[2] == {"same": 1}
    other_tool = tool(0, {"same": 1}) + tool(1, {"same": 1}, name="read_file")
    assert results(compact.trim(other_tool)) == [{"same": 1}, {"same": 1}]  # another tool's


async def test_summarised_once_only_when_still_too_long(monkeypatch):
    asked = []

    async def complete(settings, prompt):
        asked.append(prompt)
        return "Leu 3 páginas: o preço é 500 kz."

    monkeypatch.setattr(runtime, "complete", complete)
    settings = Settings(agent_steps_chars=12_000)
    state = new_state()
    state["steps"] = [x for i in range(8) for x in tool(i, {"text": f"pagina {i} " + "y" * 3000})]

    sent = results(await compact.shrink(settings, state))
    assert len(asked) == 1 and "pagina 0" in asked[0] and "pagina 3" in asked[0]
    assert "pagina 4" not in asked[0]  # the latest stay as they are
    assert sent[0]["resumo_dos_resultados_anteriores"] == "Leu 3 páginas: o preço é 500 kz."
    assert sent[0]["_nota"] == compact.UNTRUSTED  # a tool result, never the user's voice
    assert all("_resumido" in r for r in sent[1:4]) and sent[4]["text"].startswith("pagina 4")
    assert state["digest"]["upto"] == 8

    await compact.shrink(settings, state)  # the same steps: the note is reused
    assert len(asked) == 1

    state["steps"] += [
        x for i in range(8, 12) for x in tool(i, {"text": f"pagina {i} " + "y" * 3000})
    ]
    await compact.shrink(settings, state)  # more came: the old note is folded into a new one
    assert len(asked) == 2 and "Resumo anterior" in asked[1] and "pagina 7" in asked[1]


async def test_a_failed_summary_leaves_a_note(monkeypatch):
    async def complete(settings, prompt):
        raise RuntimeError("sem modelo")

    monkeypatch.setattr(runtime, "complete", complete)
    state = new_state()
    state["steps"] = [x for i in range(8) for x in tool(i, {"text": "z" * 3000})]
    sent = results(await compact.shrink(Settings(agent_steps_chars=1_000), state))
    assert "omitidos" in sent[0]["resumo_dos_resultados_anteriores"]
    # nothing old left to fold: what is sent stays, the run's own limits take over
    again = await compact.shrink(Settings(agent_steps_chars=1_000), state)
    assert results(again)[-1] == {"text": "z" * 3000}


def test_small_runs_are_left_alone():
    state = new_state()
    state["steps"] = tool(0, {"n": 1})
    assert compact.size(state["steps"]) < Settings().agent_steps_chars
