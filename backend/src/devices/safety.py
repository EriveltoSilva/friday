"""What the BAIO never touches on a PC, and what it only does after the user's yes.
Pure functions: the server checks a plan before sending it, and the PC checks again
before every step (desktop/electron/device/helper.cs keeps the same lists).

    hands_off(window) -> the app's name when it is one we never touch, else ""
    risky(text) -> True for clicks that delete, pay, send, sign... (pt and en, banking)
"""

import re

# apps where a wrong keystroke does real damage, or that hold secrets (by executable)
HANDS_OFF = {
    "cmd": "Linha de comandos", "powershell": "PowerShell", "powershell_ise": "PowerShell",
    "pwsh": "PowerShell", "windowsterminal": "Terminal", "openconsole": "Terminal",
    "conhost": "Consola", "wsl": "WSL", "wslhost": "WSL", "mintty": "mintty", "putty": "PuTTY",
    "regedit": "Editor de Registo", "mmc": "Consola de gestão", "taskmgr": "Gestor de Tarefas",
    "consent": "Controlo de Conta de Utilizador", "credentialuibroker": "Segurança do Windows",
    "1password": "1Password", "bitwarden": "Bitwarden", "keepass": "KeePass",
    "keepassxc": "KeePassXC", "lastpass": "LastPass", "mstsc": "Ambiente de Trabalho Remoto",
    "msra": "Assistência Remota", "gpedit": "Política de Grupo", "secpol": "Política de Segurança",
    "services": "Serviços", "compmgmt": "Gestão de Computadores", "certmgr": "Certificados",
}  # fmt: skip
# the same, by words in a window's title (what the model names a window by)
TITLE_WORDS = re.compile(
    r"(?i)\b(power\s?shell|linha de comandos|command prompt|terminal|regedit|editor de registo|"
    r"registry editor|gestor de tarefas|task manager|credential manager|gestor de credenciais|"
    r"gestão de credenciais|ambiente de trabalho remoto|remote desktop|keepass|bitwarden|"
    r"1password|lastpass)\b"
)

RISKY = re.compile(
    r"(?i)\b(apag\w*|elimin\w*|exclu\w*|remov\w*|pag(ar|amento|ue)\w*|transfer\w*|envi(ar|e|o)\w*|"
    r"submet\w*|aprov\w*|autoriz\w*|assin\w*|levant\w*|debit\w*|compr(ar|a)\b|encomend\w*|"
    r"confirmar (o |a )?(pagamento|transfer\w*|opera\w*|encomenda)|cancelar (a |o )?(conta|"
    r"subscri\w*|cart[aã]o|encomenda)|terminar sess[aã]o|sair da conta|format\w*|desinstal\w*|"
    r"publica\w*|delete|remove|erase|wipe|pay\w*|purchase|buy|checkout|send|submit|approve|"
    r"authori[sz]e|sign( out|-out)?|withdraw|uninstall|publish|log ?out|place order)\b"
)

MAX_STEPS = 40
STEPS = {
    "click_text", "click", "fill", "choose", "scroll", "set", "focus", "type", "key",
    "click_at", "wait",
}  # fmt: skip


def hands_off(window: str, extra: list[str] | tuple[str, ...] = ()) -> str:
    """`window`: an executable (with or without .exe) or a window's title."""
    w = (window or "").strip().lower()
    exe = w.removesuffix(".exe").rsplit("\\", 1)[-1]
    if exe in HANDS_OFF:
        return HANDS_OFF[exe]
    if any(exe == x.lower().removesuffix(".exe") or x.lower() in w for x in extra if x):
        return window
    m = TITLE_WORDS.search(window or "")
    return m.group(1) if m else ""


def risky(text: str) -> bool:
    return bool(RISKY.search(text or ""))


def check_plan(steps: list) -> str:
    """Why a plan can't be sent as it is ("" when it can)."""
    if not isinstance(steps, list) or not steps:
        return "o plano não tem passos"
    if len(steps) > MAX_STEPS:
        return f"no máximo {MAX_STEPS} passos de cada vez"
    for i, s in enumerate(steps, 1):
        if not isinstance(s, dict) or s.get("do") not in STEPS:
            return f"o passo {i} não é um que eu saiba fazer"
    return ""


def risky_steps(steps: list) -> list[str]:
    """The words of the steps that need the user's yes (clicks and choices that act)."""
    words = []
    for s in steps:
        if isinstance(s, dict) and s.get("do") in ("click_text", "click", "choose", "key", "set"):
            said = " ".join(str(s.get(k, "")) for k in ("text", "label", "option", "keys"))
            if risky(said):
                words.append(said.strip())
    return words
