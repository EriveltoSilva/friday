"""What the user reads when something fails: a stable code and one short line saying what
happened and what to do. The raw error only goes to the log.

    explain(exc, area="model") -> AppError(code, line, kind)

`kind` (auth, credit, limit, busy, down, missing) tells agents/limits.py whether another
model should take over. The rules are tried in order; the first that matches wins.
Every line fits in LINE_MAX characters (tests check it).
"""

import re
from collections.abc import Callable
from dataclasses import dataclass

LINE_MAX = 60


@dataclass(frozen=True)
class AppError:
    code: str
    line: str
    kind: str | None = None  # a provider problem another model can get around


def status_of(exc: BaseException) -> int | None:
    """The HTTP status of a provider error (google-genai: .code; httpx: .response)."""
    for e in _chain(exc):
        code = getattr(e, "code", None) or getattr(
            getattr(e, "response", None), "status_code", None
        )
        if isinstance(code, int):
            return code
    return None


def _chain(exc: BaseException) -> list[BaseException]:
    out, seen = [], exc
    while seen is not None and len(out) < 4:
        out.append(seen)
        seen = seen.__cause__ or seen.__context__
    return out


def summary(exc: BaseException) -> str:
    """The error and its causes as one lower-case string, to match the rules against."""
    parts = []
    for e in _chain(exc):
        parts.append(type(e).__name__)
        parts.append(str(getattr(e, "message", None) or e))
    return " ".join(parts).lower()


Match = Callable[[int | None, str], bool]


def _status(*codes: int) -> Match:
    return lambda status, text: status in codes


def _words(pattern: str) -> Match:
    rx = re.compile(pattern)
    return lambda status, text: bool(rx.search(text))


def _any(*matches: Match) -> Match:
    return lambda status, text: any(m(status, text) for m in matches)


CREDIT = _any(_status(402), _words(r"insufficient (balance|credit|funds)|billing|credit"))
LIMIT = _any(_status(429), _words(r"quota|resource.?exhausted|rate.?limit"))
AUTH = _any(_status(401, 403), _words(r"api.?key|permission.?denied|unauthori[sz]ed"))
TOO_LONG = _words(r"context.{0,20}(length|window|too long)|too many tokens|maximum context")
FILTERED = _words(r"safety|content.?filter|blocked.{0,20}(prompt|response)|recitation")
MISSING = _any(_status(404), _words(r"model.{0,30}not (found|exist)"))
BUSY = _any(_status(503), _words(r"overloaded|unavailable|try again later"))
NETWORK = _words(
    r"connecterror|connecttimeout|readtimeout|name resolution|connection (refused|reset)"
)

# (area, code, kind, match, line)
RULES: list[tuple[str, str, str | None, Match, str]] = [
    # the model on the user's PC (providers/pc.py): never handed to a cloud model
    ("model", "E21", None, _words(r"pcmodelerror"), "O Ollama do teu PC não respondeu. Abre-o."),
    ("model", "E12", "credit", CREDIT, "Acabou o crédito deste modelo. Escolhe outro."),
    ("model", "E11", "limit", LIMIT, "Este modelo está sem quota. Escolhe outro ou espera."),
    ("model", "E10", "auth", AUTH, "A chave do modelo foi recusada. Avisa o administrador."),
    ("model", "E16", None, TOO_LONG, "A conversa ficou longa demais. Começa uma nova."),
    ("model", "E17", None, FILTERED, "O modelo recusou responder. Pergunta de outra forma."),
    ("model", "E15", "missing", MISSING, "Este modelo não existe aqui. Escolhe outro."),
    ("model", "E13", "busy", BUSY, "O modelo está ocupado. Tenta daqui a pouco."),
    (
        "model",
        "E14",
        "down",
        _status(500, 502, 504),
        "O modelo está em baixo. Tenta daqui a pouco.",
    ),
    ("model", "E18", "down", NETWORK, "Não consegui ligar ao modelo. Tenta outra vez."),
    ("model", "E19", None, _words(r"stalled"), "O modelo deixou de responder. Tenta outra vez."),
]

FALLBACK = {"model": AppError("E20", "O modelo falhou (E20). Tenta outra vez.")}

# the agent's own stops (agents/loop.py)
STEPS = AppError("E30", "Parei aqui: atingi o limite de passos.")
TOKENS = AppError("E31", "Parei aqui: atingi o limite de tokens.")
TIME = AppError("E32", "Parei aqui: a resposta passou do tempo máximo.")
CANCELLED = AppError("E33", "Interrompido.")


def explain(exc: BaseException, area: str = "model") -> AppError:
    status, text = status_of(exc), summary(exc)
    for rule_area, code, kind, match, line in RULES:
        if rule_area == area and match(status, text):
            return AppError(code, line, kind)
    return FALLBACK.get(area, AppError("E99", "Algo correu mal (E99). Tenta outra vez."))


def event(error: AppError) -> dict:
    """The SSE event the chat sends."""
    return {"type": "error", "detail": error.line, "code": error.code}
