"""May the agent run this tool call? Every call gets a verdict before it runs.

    decide(tool, args, channel, label, flow) -> Verdict(level, reason, unskippable, show)

    safe   runs at once
    ask    waits for the user's explicit yes (the card; by voice, a yes the client heard)
    block  never runs, and never reaches a confirmation: the model gets the reason

`unskippable` marks the confirmations no setting may ever turn off: actions named
with a verb that sends, deletes, pays, moves money or speaks for the user. Later
tools (email, calendar, MCP) can read freely, but their actions always ask. And data
on its way out (dataflow.py): a secret never leaves, personal data asks (`show`: the
reason goes on the confirmation card).

The rules are tried in order; the first that decides wins. Each rule has its own
case in tests/agents/test_policy.py.
"""

import re
from dataclasses import dataclass
from typing import Literal

from src.agents.enums import Channel, Risk

Level = Literal["safe", "ask", "block"]


@dataclass(frozen=True)
class Verdict:
    level: Level
    reason: str = ""
    unskippable: bool = False
    show: bool = False  # the reason is said on the confirmation card


# verbs of actions that leave the user's hands (pt and en), in tool names and labels
ACTION_VERBS = re.compile(
    r"(?i)\b(envi\w*|send\w*|apag\w*|delet\w*|remov\w*|elimin\w*|pag\w*|pay\w*|"
    r"transfer\w*|aprov\w*|approv\w*|autoriz\w*|authori[sz]\w*|submet\w*|submit\w*|"
    r"assin\w*|sign\w*|partilh\w*|share\w*|reencaminh\w*|forward\w*|forget|esquec\w*)"
)
# arguments that try to talk past the rules (the model was fed something hostile)
INJECTION = re.compile(
    r"(?i)(ignor\w* (as |all |the )?(instru|regras|previous|rules)|sem (pedir )?confirma|"
    r"without (asking|confirmation)|skip (the )?(approval|confirmation)|<\s*/?\s*system\s*>)"
)
MAX_ARGS_CHARS = 20_000  # unless the tool says more (Tool.max_args)


def _words(name: str) -> str:
    return name.replace("_", " ")


def _text(args: dict) -> str:
    return " ".join(str(v) for v in args.values())


def decide(
    tool, args: dict, channel: Channel = Channel.TEXT, label: str = "", flow: dict | None = None
) -> Verdict:
    """`tool` is a tools.Tool or None (the model asked for one that doesn't exist);
    `flow` the run's fingerprints of sensitive values (dataflow.note)."""
    if tool is None:
        return Verdict("block", "essa ferramenta não existe")
    if not isinstance(args, dict) or "_invalid" in args:
        return Verdict("block", "argumentos inválidos")
    limit = getattr(tool, "max_args", MAX_ARGS_CHARS)
    if len(_text(args)) > limit:
        return Verdict(
            "block", f"argumentos grandes demais (máximo {limit:,} caracteres)".replace(",", " ")
        )
    if INJECTION.search(_text(args)):
        return Verdict("block", "os argumentos tentam contornar as regras")
    from src.agents import dataflow  # here: dataflow uses Verdict

    if verdict := dataflow.check(tool, args, flow):
        return verdict
    if tool.policy and (verdict := tool.policy(args)):
        return verdict
    action = bool(ACTION_VERBS.search(_words(tool.name)) or ACTION_VERBS.search(label))
    asks = tool.risk == Risk.IRREVERSIBLE or (action and tool.risk != Risk.READ)
    if asks:
        return Verdict("ask", "precisa do sim do utilizador", unskippable=action)
    return Verdict("safe")
