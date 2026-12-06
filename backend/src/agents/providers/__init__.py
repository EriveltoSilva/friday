"""The model providers the text agent can use, and which model answers.

Each provider module has:
    stream(settings, model, system, history, info, tools) -> AsyncIterator[str]
        the answer, piece by piece; fills `info` with "sources" (web pages used),
        "tokens" (the cost) and "tool_calls" (the tools the model asks for)
    complete(settings, prompt) -> str     one short, plain answer (the default model)

`history` is neutral, so a conversation can change model:
    {"role": "user" | "model", "text": ...}
    {"role": "model", "text": ..., "tool_calls": [{"id", "name", "args"}], ...}
    {"role": "tool", "id": ..., "name": ..., "result": {...}}
`tools` are [{"name", "description", "parameters": <JSON schema>}].

Besides the cloud ones: "local:<id>", the bank's own server (local.py, settings.local_llm_url),
and "pc:<name>", the Ollama on the user's PC (pc.py, offered only by the desktop app).
"""

import re
from types import ModuleType

from src.agents.providers import deepseek, gemini, local, pc
from src.core.config import Settings

PROVIDERS: dict[str, ModuleType] = {
    "gemini": gemini,
    "deepseek": deepseek,
    "local": local,
    "pc": pc,
}
KEYS = {
    "gemini": "GEMINI_API_KEY", "deepseek": "DEEPSEEK_API_KEY", "local": "BAIO_LOCAL_LLM_URL",
    "pc": "",
}  # fmt: skip
PC_MODEL = re.compile(r"^pc:[\w.:/-]{1,80}$")  # an Ollama name: llama3.2:3b, qwen3:8b...

# The models a conversation can use: (id, name, description, provider).
MODELS = [
    ("deepseek-flash", "DeepSeek Flash", "Rápido, para o dia a dia", "deepseek"),
    ("deepseek-v4-pro", "DeepSeek V4 Pro", "Mais capaz, mais lento", "deepseek"),
    ("gemini-3.8-flash", "Gemini 3.8 Flash", "Com pesquisa na web", "gemini"),
]


def provider_name(settings: Settings) -> str:
    """Who answers by default: settings.chat_provider ("auto" = DeepSeek if keyed)."""
    if settings.chat_provider == "auto":
        return "deepseek" if settings.deepseek_api_key else "gemini"
    return settings.chat_provider


def model_name(settings: Settings) -> str:
    """The default model."""
    return settings.deepseek_model if provider_name(settings) == "deepseek" else settings.chat_model


def offered(settings: Settings) -> list[tuple[str, str, str, str]]:
    """The models a conversation can use here: the cloud ones and the bank's server's
    (last read: local.refresh)."""
    own = [
        (m, m.removeprefix(local.PREFIX), "No servidor do banco", "local") for m in local.models()
    ]
    return [*MODELS, *own] if settings.local_llm_url else list(MODELS)


def provider_of(settings: Settings, model: str) -> str:
    if model.startswith(local.PREFIX):
        return "local"
    if model.startswith(pc.PREFIX):
        return "pc"
    for model_id, _, _, provider in MODELS:
        if model_id == model:
            return provider
    if model in (settings.deepseek_model, settings.chat_model):
        return "deepseek" if model == settings.deepseek_model else "gemini"
    return provider_name(settings)


def has_key(settings: Settings, provider: str) -> bool:
    if provider == "local":
        return bool(settings.local_llm_url)
    if provider == "pc":
        return True  # the PC's: whether it answers is known when asked
    return bool(settings.deepseek_api_key if provider == "deepseek" else settings.gemini_api_key)


def known(settings: Settings, model: str | None) -> bool:
    """A model this server can name: offered here, or one on the user's PC."""
    if not model:
        return False
    if PC_MODEL.match(model):
        return True
    if model.startswith(local.PREFIX):
        return bool(settings.local_llm_url)  # the list may not be read yet
    return any(m[0] == model for m in MODELS)


def resolve_model(settings: Settings, requested: str | None) -> str:
    """The model a conversation uses: its own if it can still run here, else the default."""
    if known(settings, requested) and has_key(settings, provider_of(settings, requested)):
        return requested
    return model_name(settings)


def missing_key(settings: Settings, model: str | None = None) -> str | None:
    """The .env variable the model still needs, or None when it is set."""
    provider = provider_of(settings, model) if model else provider_name(settings)
    return None if has_key(settings, provider) else KEYS[provider]


def provider(settings: Settings, model: str | None = None) -> ModuleType:
    return PROVIDERS[provider_of(settings, model) if model else provider_name(settings)]
