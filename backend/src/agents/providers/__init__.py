"""The model providers the text agent can use, and which one is answering now.

Each provider module has the same two functions:
    stream(settings, system, history, info) -> AsyncIterator[str]   the answer, piece by piece
    complete(settings, prompt) -> str                               one short, plain answer
`history` is [{"role": "user" | "model", "text": ...}]; `stream` fills `info` with
"sources" (web pages used) and "tokens" (the cost) as it goes.
"""

from types import ModuleType

from src.agents.providers import deepseek, gemini
from src.core.config import Settings

PROVIDERS: dict[str, ModuleType] = {"gemini": gemini, "deepseek": deepseek}

# The models the composer lists. Only the one answering now (model_name) is
# available: choosing per conversation comes later.
MODELS = [
    ("deepseek-flash", "DeepSeek Flash", "Rápido, para o dia a dia"),
    ("deepseek-v4-pro", "DeepSeek V4 Pro", "Mais capaz, mais lento"),
    ("gemini-3.8-flash", "Gemini 3.8 Flash", "Com pesquisa na web"),
]


def provider_name(settings: Settings) -> str:
    """Who answers: "deepseek" or "gemini" (settings.chat_provider, "auto" = DeepSeek if keyed)."""
    if settings.chat_provider == "auto":
        return "deepseek" if settings.deepseek_api_key else "gemini"
    return settings.chat_provider


def provider(settings: Settings) -> ModuleType:
    return PROVIDERS[provider_name(settings)]


def model_name(settings: Settings) -> str:
    return settings.deepseek_model if provider_name(settings) == "deepseek" else settings.chat_model


def missing_key(settings: Settings) -> str | None:
    """The .env variable the provider in use still needs, or None when it is set."""
    if provider_name(settings) == "deepseek":
        return None if settings.deepseek_api_key else "DEEPSEEK_API_KEY"
    return None if settings.gemini_api_key else "GEMINI_API_KEY"
