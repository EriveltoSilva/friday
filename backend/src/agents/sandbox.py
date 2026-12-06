"""Commands the agent runs, never on this server itself: in a throwaway container.

    classify(command) -> ("safe" | "ask" | "block", reason)
    run(settings, folder, command) -> {exit_code, stdout, stderr, timed_out}

The container (docker) sees only the area's folder (/work), has no network unless the
settings allow it, and is held to memory, CPU, process and time limits; it is removed
when the command ends. The classifier comes first anyway: commands that try to leave
the box or wreck it are blocked, and those that delete or overwrite ask the user.
Each rule has a case in tests/agents/test_sandbox.py.
"""

import asyncio
import re
import shutil
import uuid
from pathlib import Path

from src.core.config import Settings

MAX_OUTPUT = 20_000
MAX_COMMAND = 4_000

BLOCK = [
    (r":\(\)\s*\{.*\};\s*:", "isso é uma bomba de processos"),
    (r"\b(sudo|su|doas|pkexec)\b", "não corro nada como administrador"),
    (
        r"\b(mkfs|fdisk|parted|mount|umount|swapon|insmod|modprobe)\b",
        "isso mexe em discos ou no sistema",
    ),
    (r"\bdd\b[^|;&]*\bof=/dev/", "isso escreve diretamente num disco"),
    (r"/dev/(sd|nvme|hd|xvd|mem|kmem|port)", "isso mexe em dispositivos"),
    (r"\b(shutdown|reboot|halt|poweroff|init\s+[06])\b", "isso desliga a máquina"),
    (r"/var/run/docker\.sock|\bdocker\b|\bnsenter\b|\bchroot\b", "não saio da caixa de areia"),
    (r"/proc/(sys|sysrq|kcore)|/sys/", "isso mexe no núcleo do sistema"),
    (r"\brm\s+(-[a-z]*\s+)*(/|/\*|~|\$HOME)(\s|$)", "isso apagaria tudo"),
]
ASK = [
    (r"\brm\b|\bunlink\b|\brmdir\b|\bshred\b", "apaga ficheiros"),
    (r"\bmv\b", "move ou substitui ficheiros"),
    (r"\b(chmod|chown)\b", "muda permissões"),
    (r"\bgit\s+(push|reset\s+--hard|clean)\b", "muda o repositório de forma difícil de desfazer"),
    (
        r"\b(pip|pip3|npm|pnpm|yarn|apt|apt-get)\s+(install|add|remove|uninstall)\b",
        "instala ou remove pacotes",
    ),
    (r"\b(curl|wget)\b", "vai à rede"),
    (r"(^|[^>])>(?!&)\s*[^\s&|]", "escreve por cima de um ficheiro"),
    (r"\bfind\b.*-delete\b|\bxargs\b.*\brm\b", "apaga ficheiros"),
]


def shell_part(command: str) -> str:
    """The command without what is data to it: heredoc bodies, quoted text and output thrown
    away (>/dev/null). The ASK rules read this (a `>` in Python code is no redirect); the
    BLOCK rules read everything (`sh -c "sudo ..."` is still blocked)."""
    c = re.sub(r"<<-?\s*['\"]?(\w+)['\"]?([^\n]*)\n.*?\n\s*\1\b", r"<<\1\2", command, flags=re.S)
    c = re.sub(r"'[^']*'|\"(?:[^\"\\]|\\.)*\"", "''", c)
    return re.sub(r"\d?>\s*/dev/null", "", c)


def classify(command: str) -> tuple[str, str]:
    """safe / ask / block, and why (the first rule that matches)."""
    c = (command or "").strip()
    if not c:
        return "block", "o comando está vazio"
    if len(c) > MAX_COMMAND:
        return "block", "o comando é grande demais: escreve-o num ficheiro e corre o ficheiro"
    for pattern, why in BLOCK:
        if re.search(pattern, c, re.IGNORECASE):
            return "block", why
    shell = shell_part(c)
    for pattern, why in ASK:
        if re.search(pattern, shell, re.IGNORECASE):
            return "ask", why
    return "safe", ""


def available() -> bool:
    return shutil.which("docker") is not None


def docker_args(settings: Settings, folder: Path, command: str, name: str) -> list[str]:
    return [
        "docker", "run", "--rm", "-i", "--name", name,
        "--network", "bridge" if settings.sandbox_network else "none",
        "--memory", settings.sandbox_memory, "--cpus", settings.sandbox_cpus,
        "--pids-limit", "256", "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
        "--user", "1000:1000", "--read-only", "--tmpfs", "/tmp:rw,size=256m",
        "-e", "HOME=/tmp", "-v", f"{folder}:/work:rw", "-w", "/work",
        settings.sandbox_image, "sh", "-c", command,
    ]  # fmt: skip


def _cut(data: bytes) -> str:
    text = data.decode("utf-8", errors="replace")
    return text if len(text) <= MAX_OUTPUT else text[:MAX_OUTPUT] + "\n…(cortado)"


async def run(settings: Settings, folder: Path, command: str) -> dict:
    if not available():
        return {"error": "não há caixa de areia neste servidor (docker): não posso correr comandos"}
    name = f"baio-sandbox-{uuid.uuid4().hex[:12]}"
    proc = await asyncio.create_subprocess_exec(
        *docker_args(settings, folder, command, name),
        stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        out, err = await asyncio.wait_for(proc.communicate(), settings.sandbox_timeout_s)
        timed_out = False
    except TimeoutError:  # the container itself must go, not just the docker client
        killer = await asyncio.create_subprocess_exec(
            "docker",
            "kill",
            name,
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
        )
        await killer.wait()
        proc.kill()
        out, err = await proc.communicate()
        timed_out = True
    return {
        "exit_code": proc.returncode,
        "stdout": _cut(out),
        "stderr": _cut(err),
        "timed_out": timed_out,
    }
