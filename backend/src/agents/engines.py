"""The agents for complex tasks (J14): Claude Code or Codex, run without a window.

Two places, as the user chooses in Settings ("Agente para tarefas complexas"):

    pc       on the user's PC (desktop app paired, devices/), with their own account and
             their own machine: scales with the users; only inside authorized folders
    server   in a container on the worker (agents/sandbox.py, engine_image) that sees only
             the agent's folder, with the organization's API key; at most
             engine_concurrency at once per worker process

    where_installed(settings, user_id) -> {"pc": {...}, "server": [...], "server_enabled"}

BAIO_ENGINES_ENABLED=false turns off the server's (the cloud's): Settings say the
administrator did. On the PC it is always the user's choice: their machine, their account.
    pick(choice, where, found)         -> (place, engine id) or raise EngineError
"""

import os
import uuid

from src.agents import sandbox
from src.core.config import Settings

NAMES = {"claude": "Claude Code", "codex": "Codex"}
PLACES = {"pc": "no teu PC", "server": "no servidor"}
NONE_INSTALLED = (
    "Não há nenhum agente de código disponível: nem no PC do utilizador (Claude Code ou "
    "Codex instalado, com a app do BAIO ligada) nem no servidor. Faz tu, com run_command, "
    "e diz ao utilizador como ter um."
)


DISABLED = (
    "o administrador desativou o agente para tarefas complexas no servidor: só no PC do "
    "utilizador (com a app do BAIO ligada), ou faz tu, com run_command"
)


class EngineError(Exception):
    pass


def on_server(settings: Settings, environ: dict | None = None) -> list[str]:
    """The engines the server can run: its image is set, there is docker, and the engine's
    key is in the environment (without it the engine can't sign in)."""
    if not settings.engine_image or not sandbox.available():
        return []
    env = os.environ if environ is None else environ
    return [
        e
        for e in settings.server_engines
        if e in NAMES and any(env.get(k) for k in sandbox.ENGINE_KEYS[e])
    ]


async def where_installed(settings: Settings, user_id: uuid.UUID) -> dict:
    from src.devices import relay  # lazily: rule 3

    pcs = await relay.online_devices(user_id)
    pc = pcs[0] if pcs else None
    return {
        "server_enabled": settings.engines_enabled,
        "pc": {
            "online": pc is not None,
            "name": pc.name if pc else None,
            "engines": [e for e in (pc.engines if pc else []) if e in NAMES],
        },
        "server": on_server(settings) if settings.engines_enabled else [],
    }


def pick(choice: str, where: str, found: dict) -> tuple[str, str]:
    """The place and engine to use. The PC first on "auto": the user's own account, and
    the work doesn't load the servers."""
    if choice == "none":
        raise EngineError(
            "o utilizador desligou o agente para tarefas complexas nas definições: faz tu"
        )
    engines = [choice] if choice in NAMES else list(NAMES)
    places = [where] if where in PLACES else list(PLACES)
    has = {"pc": found["pc"]["engines"], "server": found["server"]}
    for place in places:
        for engine in engines:
            if engine in has[place]:
                return place, engine
    if where == "server" and not found.get("server_enabled", True):
        raise EngineError(DISABLED)
    if where == "pc" and not found["pc"]["online"]:
        raise EngineError(
            "o PC do utilizador não está ligado: abre a app do BAIO no PC (emparelhado), ou "
            "escolhe o servidor em Definições"
        )
    if where in PLACES or choice in NAMES:
        off = {"server": "no servidor (desativado pelo administrador)"}
        names = {**PLACES, **(off if not found.get("server_enabled", True) else {})}
        there = " nem ".join(names[p] for p in places)
        what = f"o {NAMES[choice]} não está" if choice in NAMES else "não há agente de código"
        raise EngineError(
            f"{what} disponível {there}: o utilizador pode escolher outro em Definições, "
            "ou faz tu, com run_command"
        )
    raise EngineError(NONE_INSTALLED)
