"""Settings, read from config.json and ASSISTANT_* environment variables."""

import os
from functools import lru_cache
from pathlib import Path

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
    # The assistant's personality, sent as the system instruction.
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
