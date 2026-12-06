"""Where the data goes (OpenJarvis' security/taint.py, made finer): what a tool brings back
gets labels, and a sensitive value on its way out of the bank is stopped or confirmed.

    labels(tool, text) -> {"pessoal", "segredo", "externo"}   a tool result's labels
    note(state, tool, result) -> labels       the result's labels; its sensitive values are
                                              kept in the run (state["flow"]) as sha256
                                              fingerprints, never as text
    check(tool, args, flow) -> Verdict | None before a tool that sends data out (SINKS)

OpenJarvis taints the whole run: after one email is read, any web search is refused. Here
the values themselves are followed: an email address, an account, card, IBAN or phone
number, or a key read in a result, found again in the arguments of a call that leaves
(a page fetched, a web search, another agent, a write through an MCP server):
  - a secret (a key, a token, a password) never leaves: block;
  - personal data leaves only with the user's yes, which no setting skips.
The same data typed in the arguments counts too (the model may have copied it from the
conversation).
"""

import hashlib
import re

from src.agents.policy import Verdict
from src.core.redact import PERSONAL, SECRETS

PERSONAL_LABEL, SECRET_LABEL, EXTERNAL_LABEL = "pessoal", "segredo", "externo"
# the tools that send what they are given out of the bank, and how to say where
SINKS = {
    "web_fetch": "um site",
    "web_search": "a pesquisa na web",
    "send_agent": "outro agente",
    "tell_agent": "outro agente",
    "use_connection": "uma app ligada (MCP)",
}
MAX_KEPT = 2000  # fingerprints in one run


def _norm(value: str) -> str:
    """The same value however written: digits only for numbers, lower case for the rest."""
    digits = re.sub(r"\D", "", value)
    return digits if len(digits) >= 8 and not re.search(r"[a-z@]", value.lower()) else value.lower()


def _print(value: str) -> str:
    return hashlib.sha256(_norm(value).encode()).hexdigest()[:24]


def found(text: str) -> dict[str, str]:
    """The sensitive values in a text: {fingerprint: label}."""
    out: dict[str, str] = {}
    for patterns, label in ((PERSONAL, PERSONAL_LABEL), (SECRETS, SECRET_LABEL)):
        for pattern, _ in patterns:
            for m in pattern.finditer(text):
                value = m.group(0).strip()
                if len(value) >= 6:
                    out[_print(value)] = label  # a secret wins over the same text as personal
    return out


def labels(tool, text: str) -> set[str]:
    kinds = set(found(text).values())
    if tool is not None and getattr(tool, "external", False):
        kinds.add(EXTERNAL_LABEL)
    return kinds


def note(state: dict, tool, result: dict) -> list[str]:
    """After a tool ran: its result's labels (sorted, for the model to read with it)."""
    text = str(result)
    flow = state.setdefault("flow", {})
    for fingerprint, label in found(text).items():
        if len(flow) < MAX_KEPT or fingerprint in flow:
            flow[fingerprint] = SECRET_LABEL if flow.get(fingerprint) == SECRET_LABEL else label
    return sorted(labels(tool, text))


def check(tool, args: dict, flow: dict | None) -> Verdict | None:
    if tool is None or tool.name not in SINKS:
        return None
    where = SINKS[tool.name]
    out = found(" ".join(str(v) for v in args.values()))
    seen = flow or {}
    kinds = {seen.get(f, label) for f, label in out.items()}
    if SECRET_LABEL in kinds:
        return Verdict("block", f"um segredo (chave, token ou palavra-passe) não sai para {where}")
    if PERSONAL_LABEL in kinds:
        return Verdict(
            "ask",
            f"vão sair dados pessoais (email, conta ou telefone) para {where}",
            unskippable=True,
            show=True,
        )
    return None
