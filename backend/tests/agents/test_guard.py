"""The loop guard (agents/loop.py): the same result again and again, calls going round,
a tool used more than its budget in one run."""

import dataclasses

from src.agents import loop
from src.agents.tools import TOOLS
from tests.agents.test_loop import ask, call, new_chat
from tests.conftest import signup

TOOL = TOOLS["search_history"]


def run(state: dict, calls: list[tuple[str, dict, dict]]) -> list[str]:
    """Each (name, args, result) through the guard: what happened to it."""
    out = []
    for name, args, result in calls:
        refused, warning = loop._guard_check(state, dataclasses.replace(TOOL, name=name), args)
        if refused:
            out.append("refused")
            continue
        loop._guard_saw(state, name, args, result, True)
        out.append("warned" if warning else "ran")
    return out


def test_the_same_result_three_times_even_apart():
    a, b, c = ("a", {"q": 1}, {"r": 1}), ("b", {"q": 2}, {"r": 2}), ("c", {"q": 3}, {"r": 3})
    assert run(loop.new_state(), [a, b, a, c, a, a]) == ["ran"] * 5 + ["refused"]
    changing = [("a", {"q": 1}, {"r": i}) for i in range(5)]  # it changes each time: fine
    assert run(loop.new_state(), changing) == ["ran"] * 5


def test_going_round_is_warned_then_refused():
    a, b, c = ("a", {}, {"r": 1}), ("b", {}, {"r": 2}), ("c", {}, {"r": 3})
    state = loop.new_state()
    two = run(state, [a, b, a, b, a, b, a])  # the second round is done at the 4th call
    assert two == ["ran", "ran", "ran", "warned", "ran", "ran", "refused"]
    state = loop.new_state()
    assert run(state, [a, b, c, a, b, c])[-1] == "warned"
    a2 = ("a", {}, {"r": 9})  # something changed in the round: not a circle
    assert run(loop.new_state(), [a, b, a2, b, a]) == ["ran"] * 5


def test_budget_per_tool_in_a_run():
    state = loop.new_state()
    tool = dataclasses.replace(TOOL, name="poll", budget=3)
    for i in range(3):
        assert loop._guard_check(state, tool, {"i": i}) == (None, None)
        loop._guard_saw(state, "poll", {"i": i}, {"r": i}, True)
    refused, _ = loop._guard_check(state, tool, {"i": 9})
    assert "3 vezes neste pedido" in refused
    assert TOOLS["list_agents"].budget == 6 and TOOLS["read_file"].budget == 20


def test_an_old_saved_state_still_works():
    state = {"guard": {"last": None, "fails": {"x": 1}}}  # saved before the new guard
    assert loop._guard_check(state, TOOL, {}) == (None, None)
    assert state["guard"]["fails"] == {"x": 1} and state["guard"]["history"] == []


async def test_the_model_reads_the_warning(settings, client, agent):
    auth = await signup(client)
    chat_id = await new_chat(client, auth)
    a, b = call("search_history", query="a"), call("remember", fact="Gosta de chá")
    rounds = [a, b, a, b]
    agent["script"] = [{"tool_calls": [{**c, "id": f"c{i}"}]} for i, c in enumerate(rounds)]
    await ask(client, auth, chat_id)
    fourth = agent["stream"][-1]["history"][-1]["result"]
    assert fourth["_aviso"] == loop.CYCLE_WARNING
