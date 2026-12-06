"""Which model answers a conversation that has none of its own: a cheap one for a short
question, a strong one for work of many steps. Plain rules, nothing learned (OpenJarvis
learns its router; a bank wants to read why). Before the fallback (limits.py), which
still applies to the model chosen here.

    route(settings, question, tools_before) -> model | None   None: the default model

On only when settings.route_simple_model and route_strong_model both name models that
can run here.
"""

import re

from src.agents.providers import has_key, known, provider_of
from src.core.config import Settings

LONG = 600  # characters: a question this long is usually a task
MANY_TOOLS = 3  # the last answer used this many: the work goes on
WORK = re.compile(
    r"(?i)\b(analis\w*|compar\w*|relat[oó]rios?|plano|planeia\w*|passo a passo|estrat[eé]gi\w*|"
    r"c[oó]digo|programa\w*|scripts?|folhas? de c[aá]lculo|excel|apresenta[cç][aã]o|slides|"
    r"investiga\w*|pesquisa\w* (sobre|na web)|constr[oó]i\w*|automatiza\w*|prepara\w* (um|uma|o|a)|"
    r"revê|rev[eê] (este|o|a)|audita\w*|calcula\w*|analy[sz]\w*|compare|report|step by step|"
    r"build|write (a|an|the) (report|plan|script))\b"
)


def is_work(question: str, tools_before: int = 0) -> bool:
    q = question.strip()
    lines = [line for line in q.splitlines() if line.strip()]
    return (
        len(q) > LONG
        or len(lines) >= 6  # a list of things to do
        or q.count("?") >= 3
        or tools_before >= MANY_TOOLS
        or bool(WORK.search(q))
    )


def _ready(settings: Settings, model: str) -> bool:
    return known(settings, model) and has_key(settings, provider_of(settings, model))


def route(settings: Settings, question: str, tools_before: int = 0) -> str | None:
    simple, strong = settings.route_simple_model, settings.route_strong_model
    if not (simple and strong and _ready(settings, simple) and _ready(settings, strong)):
        return None
    return strong if is_work(question, tools_before) else simple
