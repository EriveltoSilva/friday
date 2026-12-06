"""O8: where the data goes: tool results get labels, a secret never leaves, personal data
leaves only with a yes that can't be skipped."""

import json

from src.agents import dataflow, policy
from src.agents.tools import TOOLS
from tests.agents.test_loop import ask, call, new_chat
from tests.conftest import signup


def test_found_and_labels():
    text = (
        "Paulo <paulo.santos@empresa.ao>, conta AO06 0040 0000 1234 5678 1012 3, "
        "sk-abcdefghijklmnop1234"
    )
    kinds = sorted(dataflow.found(text).values())
    assert kinds == ["pessoal", "pessoal", "segredo"]
    assert dataflow.labels(TOOLS["web_fetch"], "nada aqui") == {"externo"}
    assert dataflow.labels(TOOLS["calculator"], "nada aqui") == set()
    assert dataflow.labels(None, "a@b.ao") == {"pessoal"}


def test_note_keeps_fingerprints_never_text():
    state: dict = {}
    kinds = dataflow.note(state, TOOLS["my_inbox"], {"emails": [{"from": "rui@banco.ao"}]})
    assert kinds == ["externo", "pessoal"]
    assert "rui@banco.ao" not in json.dumps(state["flow"])
    # a value seen as a secret stays a secret
    state["flow"][next(iter(dataflow.found("token=abcdefgh12345678")))] = "segredo"
    dataflow.note(state, None, {"x": "token=abcdefgh12345678"})
    assert "segredo" in state["flow"].values()


def test_check():
    web = TOOLS["web_search"]
    assert dataflow.check(TOOLS["calculator"], {"expression": "a@b.ao"}, {}) is None
    assert dataflow.check(None, {}, {}) is None
    assert dataflow.check(web, {"query": "tempo em Luanda"}, {}) is None

    blocked = dataflow.check(web, {"query": "ghp_abcdefghijklmnopqrstuvwxyz0123456789AB"}, None)
    assert blocked.level == "block" and "segredo" in blocked.reason

    flow: dict = {}
    dataflow.note(flow, TOOLS["my_inbox"], {"body": "Liga para 923 456 789 ou 923-456-789"})
    asked = dataflow.check(web, {"query": "quem é 923456789"}, flow["flow"])  # written differently
    assert (asked.level, asked.unskippable, asked.show) == ("ask", True, True)
    assert "a pesquisa na web" in asked.reason
    agent = dataflow.check(TOOLS["send_agent"], {"task": "escreve a ana@banco.ao"}, None)
    assert agent.level == "ask" and "outro agente" in agent.reason


def test_decide_uses_it():
    verdict = policy.decide(TOOLS["web_fetch"], {"url": "https://x.ao/?q=ana@banco.ao"}, flow={})
    assert verdict.level == "ask" and verdict.show
    assert policy.decide(TOOLS["web_fetch"], {"url": "https://x.ao/"}).level == "safe"


async def test_personal_data_on_its_way_out_asks(settings, client, agent):
    auth = await signup(client)
    old = await new_chat(client, auth)
    await ask(client, auth, old, "O email do Paulo Santos é paulo.santos@empresa.ao")
    chat_id = await new_chat(client, auth)
    agent["script"] = [
        {"tool_calls": [call("search_history", query="email Paulo Santos")]},
        {"tool_calls": [call("web_search", "c2", query="paulo.santos@empresa.ao linkedin")]},
    ]
    _, events = await ask(client, auth, chat_id, "Procura o Paulo na web")
    confirm = next(e for e in events if e["type"] == "confirm")
    assert "vão sair dados pessoais" in confirm["call"]["label"]
    seen = next(h for h in agent["stream"][-1]["history"] if h.get("role") == "tool")
    assert "pessoal" in seen["result"]["_etiquetas"]
