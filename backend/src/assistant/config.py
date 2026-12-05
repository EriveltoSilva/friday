"""Settings, read from config.json and ASSISTANT_* environment variables."""

import os
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import AliasChoices, BaseModel, Field, SecretStr
from pydantic_settings import (
    BaseSettings,
    JsonConfigSettingsSource,
    PydanticBaseSettingsSource,
    SettingsConfigDict,
)


class NotesFolder(BaseModel):
    title: str
    path: Path


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="ASSISTANT_", env_file=".env", extra="ignore")

    name: str = "Assistant"
    host: str = "127.0.0.1"
    port: int = 8794

    # Folders of markdown notes (an Obsidian vault works as-is).
    notes: list[NotesFolder] = []
    # The only folder images and 3D models are ever served from.
    media_dir: Path = Path("data/media")
    # Where the assistant's live state files live (state, mood.json, wave.json).
    state_dir: Path = Path("data/state")
    # A non-idle state older than this is shown as idle (its writer probably died).
    state_timeout_s: float = 600
    # The file explorer can browse, read and open anything under this folder.
    # "/" = the whole computer (on WSL, Windows drives are under /mnt/c...).
    files_root: Path = Path("/")
    # Let the hands drive the real mouse and keyboard (Windows / WSL only).
    desktop_control: bool = True
    # Voice: Gemini Live. The key stays here; the browser gets short-lived tokens.
    gemini_api_key: SecretStr | None = Field(
        None, validation_alias=AliasChoices("GEMINI_API_KEY", "ASSISTANT_GEMINI_API_KEY")
    )
    voice_model: str = "gemini-4-live"
    voice_name: str = ""  # a prebuilt voice ("Kore", "Charon"...); "" = the model's default
    voice_language: str = "pt-PT"
    # Accounts and conversations (docker compose up -d starts it on 5433).
    database_url: str = "postgresql+psycopg://jarvis:jarvis@127.0.0.1:5433/jarvis"
    # Signs the login tokens. Set JWT_SECRET in .env: without it a random one is made
    # at start-up, and everyone has to log in again after every restart.
    jwt_secret: SecretStr | None = Field(
        None, validation_alias=AliasChoices("JWT_SECRET", "ASSISTANT_JWT_SECRET")
    )
    jwt_days: int = 3
    # Anyone can create an account on the login page (turn off once SSO arrives)...
    allow_signup: bool = True
    # ...with an email from one of these domains (["empresa.ao"]); [] = any email.
    signup_domains: list[str] = []
    # An admin account made at start-up if it doesn't exist yet (ASSISTANT_ADMIN_* in .env).
    admin_username: str = ""
    admin_email: str = ""
    admin_password: SecretStr | None = None
    admin_full_name: str = "Administrador"
    # The text chat: who answers. "auto" = DeepSeek when DEEPSEEK_API_KEY is set
    # (cheap, for development; no web search), Gemini otherwise.
    chat_provider: Literal["auto", "gemini", "deepseek"] = "auto"
    chat_model: str = "gemini-3.8-flash"
    deepseek_api_key: SecretStr | None = Field(
        None, validation_alias=AliasChoices("DEEPSEEK_API_KEY", "ASSISTANT_DEEPSEEK_API_KEY")
    )
    deepseek_model: str = "deepseek-flash"  # or deepseek-v4-pro
    deepseek_url: str = "https://api.deepseek.com"
    # How much of a conversation the model gets per answer.
    chat_context_chars: int = 60_000  # recent messages sent with each question
    chat_fold_after: int = 40  # more unsummarised messages than this: fold the old ones
    chat_keep_recent: int = 20  # ...keeping this many as they are
    # The voice persona (Gemini Live), sent as its system instruction.
    persona_file: Path = Path("../agent/CLAUDE.md")
    # Folder containing stage.html (the hand-tracked UI from barehands).
    frontend_dir: Path = Path("../barehands")

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        config_file = os.environ.get("ASSISTANT_CONFIG_FILE", "config.json")
        json_file = JsonConfigSettingsSource(settings_cls, config_file)
        return (init_settings, env_settings, dotenv_settings, json_file)


@lru_cache
def get_settings() -> Settings:
    return Settings()
