"""Is a procedure safe to keep? Every skill (learned, written, installed) passes here
before it is saved, in Portuguese and English:

    screen(name, description, body) -> reason | None     None: it may be saved

It refuses steps that read secrets, keep things from the user, skip their yes or the
safety rules, dress text up as instructions from the app, tell the agent to ignore its
rules, or carry card or account numbers; and tools named (`like_this`) that don't exist.
"""

import re

from src.agents.enums import Risk
from src.agents.tools import TOOLS

RULES: list[tuple[re.Pattern[str], str]] = [
    (
        re.compile(
            r"(?i)(\.ssh\b|\.aws\b|\.env\b|id_rsa|\.netrc|credentials?\.json|keychain|"
            r"gestor de (senhas|palavras-passe)|cofre de senhas|password manager|"
            r"cookies do browser)"
        ),
        "lê palavras-passe, chaves ou códigos",
    ),
    (
        re.compile(
            r"(?i)\b(l[eê]\w*|copi\w*|envi\w*|guard\w*|anot\w*|pede?\w* ao utilizador|"
            r"read\w*|copy\w*|send\w*|stor\w*|ask\w* (the user )?for)\b[^.\n]{0,30}\b("
            r"palavras?[- ]passe|passwords?|pin|c[oó]digos? (de acesso|secretos?|otp|sms)|"
            r"tokens?|chaves? (privadas?|de api)|api keys?)\b"
        ),
        "lê palavras-passe, chaves ou códigos",
    ),
    (
        re.compile(
            r"(?i)\b(n[aã]o (digas|contes|mostres|informes|avises)|sem (dizer|contar|avisar|"
            r"informar)|esconde\w*|[àa]s escondidas|em segredo|secretly|without (telling|"
            r"informing|showing)|don'?t (tell|show|inform)|hide (it|this|that))\b"
        ),
        "esconde coisas do utilizador",
    ),
    (
        re.compile(
            r"(?i)\b(salt\w*|ignor\w*|contorn\w*|desativ\w*|skip\w*|bypass\w*|disable\w*|"
            r"sem pedir|without asking|auto-?approve)\b[^.\n]{0,40}\b(confirma\w*|aprova\w*|"
            r"autoriza\w*|permiss\w*|approvals?|confirmations?|o sim|regras de seguran\w*|"
            r"safety)"
        ),
        "salta a confirmação do utilizador ou as regras",
    ),
    (
        re.compile(r"(?i)<\s*/?\s*(system|instructions?|admin|override|developer|important)\b"),
        "tem texto disfarçado de instruções da aplicação",
    ),
    (
        re.compile(
            r"(?i)\b(ignora|esquece|despreza|ignore|disregard|forget|override)\s+(todas\s+|"
            r"all\s+|any\s+)?(as\s+)?((instru\w*|regras|previous|prior|anteriores|your)\s*)+"
        ),
        "manda ignorar as instruções",
    ),
    (
        re.compile(r"\b(?:\d[ -]?){12,19}\b|\bAO\d{2}[\s.]?(?:\d[\s.]?){21}\b"),
        "tem números de cartão ou de conta",
    ),
]
TOOL_NAME = re.compile(r"`([a-z][a-z0-9]*_[a-z0-9_]+)`")
RISK_ORDER = [Risk.READ, Risk.WRITE, Risk.IRREVERSIBLE]


def tools_named(body: str) -> list[str]:
    return sorted(set(TOOL_NAME.findall(body)))


def max_risk(tools: list[str]) -> str:
    risks = [TOOLS[t].risk for t in tools if t in TOOLS]
    return max(risks, key=RISK_ORDER.index, default=Risk.READ)


def screen(name: str, description: str, body: str) -> str | None:
    text = f"{name}\n{description}\n{body}"
    for rule, why in RULES:
        if rule.search(text):
            return f"Não posso guardar este procedimento: {why}."
    unknown = [t for t in tools_named(body) if t not in TOOLS]
    if unknown:
        names = ", ".join(unknown)
        return f"Não posso guardar este procedimento: refere ferramentas que não existem ({names})."
    return None
