"""The coding engines the builder can hand complex work to (J14): Claude Code or Codex,
run without a window in the agent's folder. The user chooses one in Settings
("Agente para tarefas complexas"); an engine is usable only when it is installed on
this server.

    listed(settings)          -> [{id, name, installed}] for the settings page
    pick(settings, choice)    -> (name, command) or raise EngineError (in plain words)
"""

import shutil
from dataclasses import dataclass

from src.core.config import Settings


@dataclass(frozen=True)
class Engine:
    name: str
    program: str
    command: str  # {task} is one argument, never through a shell


ENGINES = {
    "claude": Engine(
        "Claude Code",
        "claude",
        "claude -p {task} --allowedTools Write,Read,Edit,Glob,Grep --output-format text",
    ),
    "codex": Engine("Codex", "codex", "codex exec --full-auto --skip-git-repo-check {task}"),
}
NONE_INSTALLED = (
    "Não há nenhum motor de código instalado neste servidor (nem o Claude Code nem o Codex): "
    "faz tu, com run_command, e diz ao utilizador que o administrador pode instalar um."
)


class EngineError(Exception):
    pass


def installed(engine: Engine) -> bool:
    return shutil.which(engine.program) is not None


def listed(settings: Settings) -> list[dict]:
    found = [{"id": k, "name": e.name, "installed": installed(e)} for k, e in ENGINES.items()]
    if settings.builder_command:  # the administrator's own engine
        found.insert(0, {"id": "server", "name": "O do servidor", "installed": True})
    return found


def pick(settings: Settings, choice: str) -> tuple[str, str]:
    if choice == "none":
        raise EngineError(
            "o utilizador desligou o agente para tarefas complexas nas definições: faz tu"
        )
    if choice in ENGINES:
        engine = ENGINES[choice]
        if not installed(engine):
            raise EngineError(
                f"o {engine.name} não está instalado neste servidor: o utilizador pode escolher "
                "outro em Definições, ou faz tu, com run_command"
            )
        return engine.name, engine.command
    if settings.builder_command:  # auto: the administrator's first, then whichever is installed
        return "O do servidor", settings.builder_command
    for engine in ENGINES.values():
        if installed(engine):
            return engine.name, engine.command
    raise EngineError(NONE_INSTALLED)
