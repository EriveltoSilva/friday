"""Models that can't be used for now, and the next one to try.

When a provider says "out of quota", "out of credit", "overloaded", refuses its key,
doesn't know the model or can't be reached, the run notes it here and carries on with
the next free model (agents/errors.py says which kind of failure it was). A model that
doesn't exist is skipped alone; any other failure takes its whole provider out.

    limit_from(exc) -> (kind, until) | None     what this failure means, and until when
    mark(key, kind, until)                      note it (kept if a later one exists)
    limited() -> {key: (kind, until)}           what is out right now
    next_model(settings, tried) -> str | None   the first free model not tried yet
    handoff_note(...)                           what the model taking over is told

How long a provider is left alone, when the error doesn't say: COOLDOWN, kept between
30 seconds and a day.
"""

import datetime as dt
import email.utils
import re

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert

from src.agents import errors
from src.agents.models import ProviderLimit
from src.agents.providers import MODELS, has_key, model_name, provider_of
from src.core.config import Settings
from src.core.database import get_sessionmaker, utcnow

MIN = 60
COOLDOWN = {
    "limit": 5 * MIN,
    "credit": 60 * MIN,
    "busy": 2 * MIN,
    "auth": 10 * MIN,
    "missing": 30 * MIN,
    "down": 2 * MIN,
}
SHORTEST, LONGEST = 30, 24 * 60 * MIN
BECAUSE = {
    "limit": "atingiu o limite de utilização",
    "credit": "ficou sem crédito",
    "busy": "está sobrecarregado",
    "auth": "a chave foi recusada",
    "missing": "esse modelo não existe na conta",
    "down": "não responde",
}
_IN = re.compile(
    r"(?i)(?:try again|retry) in (\d+(?:\.\d+)?)\s*(ms|s|sec|seconds?|m|min|minutes?|h|hours?)\b"
)
_RETRY_DELAY = re.compile(r"(?i)retry.?delay\W+(\d+(?:\.\d+)?)s")


def _unit(u: str) -> float:
    u = u.lower()
    return 0.001 if u == "ms" else 3600 if u.startswith("h") else 60 if u.startswith("m") else 1


def retry_after(exc: BaseException, now: dt.datetime) -> dt.datetime | None:
    """When the provider says it resets: a Retry-After header, or "try again in 20s"."""
    for e in errors._chain(exc):
        headers = getattr(getattr(e, "response", None), "headers", None) or {}
        value = headers.get("retry-after") if hasattr(headers, "get") else None
        if value:
            if value.strip().isdigit():
                return now + dt.timedelta(seconds=int(value))
            try:
                return email.utils.parsedate_to_datetime(value)
            except (TypeError, ValueError):
                pass
    text = errors.summary(exc)
    if m := _IN.search(text) or _RETRY_DELAY.search(text):
        unit = m.group(2) if m.lastindex and m.lastindex >= 2 else "s"
        return now + dt.timedelta(seconds=float(m.group(1)) * _unit(unit))
    return None


def limit_from(
    exc: BaseException, now: dt.datetime | None = None
) -> tuple[str, dt.datetime] | None:
    kind = errors.explain(exc).kind
    if not kind:
        return None
    now = now or utcnow()
    at = retry_after(exc, now) or now + dt.timedelta(seconds=COOLDOWN[kind])
    shortest, longest = now + dt.timedelta(seconds=SHORTEST), now + dt.timedelta(seconds=LONGEST)
    return kind, min(longest, max(shortest, at))


def key_of(settings: Settings, model: str, kind: str) -> str:
    provider = provider_of(settings, model)
    return f"{provider}:{model}" if kind == "missing" else provider


async def mark(key: str, kind: str, until: dt.datetime) -> None:
    async with get_sessionmaker()() as db:
        stmt = insert(ProviderLimit).values(key=key, kind=kind, until=until)
        stmt = stmt.on_conflict_do_update(
            index_elements=[ProviderLimit.key],
            set_={"kind": kind, "until": until},
            where=ProviderLimit.until < until,
        )
        await db.execute(stmt)
        await db.commit()


async def limited() -> dict[str, tuple[str, dt.datetime]]:
    async with get_sessionmaker()() as db:
        await db.execute(delete(ProviderLimit).where(ProviderLimit.until <= utcnow()))
        rows = (await db.scalars(select(ProviderLimit))).all()
        await db.commit()
        return {r.key: (r.kind, r.until) for r in rows}


def is_free(settings: Settings, model: str, out: dict) -> bool:
    provider = provider_of(settings, model)
    return has_key(settings, provider) and provider not in out and f"{provider}:{model}" not in out


async def next_model(settings: Settings, tried: list[str]) -> str | None:
    """The default model first, then the others offered, skipping what's out or tried."""
    out = await limited()
    order = [model_name(settings), *[m[0] for m in MODELS]]
    for model in dict.fromkeys(order):
        if model not in tried and is_free(settings, model, out):
            return model
    return None


async def pick(settings: Settings, model: str) -> str:
    """Before a run: the chat's model if it is free, else the next free one (or itself)."""
    if is_free(settings, model, await limited()):
        return model
    return await next_model(settings, [model]) or model


def model_label(model: str) -> str:
    return next((m[1] for m in MODELS if m[0] == model), model)


def handoff_note(user_name: str, failed: str, kind: str, until: dt.datetime, words: str) -> str:
    """What the model taking over is told: what happened, and the user's exact words."""
    quoted = words.strip()
    if len(quoted) > 1500:
        quoted = f"{quoted[:1500]}… [mais {len(quoted) - 1500} caracteres]"
    when = until.astimezone().strftime("%H:%M")
    return (
        f"\n\n## Passagem (nota do sistema, não do utilizador)\nO modelo {model_label(failed)} "
        f"{BECAUSE.get(kind, 'não está disponível')} (volta a ser tentado por volta das {when}); "
        f"continuas tu, com a conversa até aqui. Palavras exatas de {user_name}: «{quoted}». "
        "Faz exatamente o que pediu, no sentido das suas palavras: não reformules nem acrescentes "
        "tarefas. Começa com uma frase curta a dizer que estás a substituir o outro modelo."
    )
