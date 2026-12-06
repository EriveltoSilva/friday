"""Settings, read from config.json, .env and BAIO_* environment variables.

Routes get them with `settings: SettingsDep`, so tests can swap them
(`app.dependency_overrides[get_settings]`). Code outside a request calls
`get_settings()`.
"""

import os
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from fastapi import Depends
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


def _secret(name: str) -> AliasChoices:
    """A key read from NAME or BAIO_NAME."""
    return AliasChoices(name, f"BAIO_{name}")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="BAIO_", env_file=".env", extra="ignore")

    # ---------------------------------------------------------------- the app
    name: str = "BAIO"
    api_prefix: str = "/api/v1"
    # Browsers allowed to call the API directly. The web and desktop apps go through
    # their own proxy (same origin), so this stays empty unless something else needs it.
    cors_origins: list[str] = []

    # ---------------------------------------------------------------- database
    # docker compose up -d starts it on 5433. psycopg 3: the same URL is used async
    # by the app and sync by Alembic.
    database_url: str = "postgresql+psycopg://jarvis:jarvis@127.0.0.1:5433/jarvis"

    # ---------------------------------------------------------------- accounts
    # Signs the login tokens. Set JWT_SECRET in .env: without it a random one is made
    # at start-up, and everyone has to log in again after every restart.
    jwt_secret: SecretStr | None = Field(None, validation_alias=_secret("JWT_SECRET"))
    # seals the audit chain (agents/audit.py); empty: derived from JWT_SECRET. Keep it apart
    # from the database: whoever can change both can rewrite the history.
    audit_key: SecretStr | None = Field(None, validation_alias=_secret("AUDIT_KEY"))
    jwt_days: int = 3
    # Anyone can create an account on the login page (turn off once SSO arrives)...
    allow_signup: bool = True
    # ...with an email from one of these domains (["empresa.ao"]); [] = any email.
    signup_domains: list[str] = []
    # An admin account made at start-up if it doesn't exist yet (BAIO_ADMIN_* in .env).
    admin_username: str = ""
    admin_email: str = ""
    admin_password: SecretStr | None = None
    admin_full_name: str = "Administrador"

    # ---------------------------------------------------------------- the text agent
    # Who answers. "auto" = DeepSeek when DEEPSEEK_API_KEY is set (cheap, for
    # development; no web search), Gemini otherwise.
    chat_provider: Literal["auto", "gemini", "deepseek"] = "auto"
    chat_model: str = "gemini-3.8-flash"
    gemini_api_key: SecretStr | None = Field(None, validation_alias=_secret("GEMINI_API_KEY"))
    deepseek_api_key: SecretStr | None = Field(None, validation_alias=_secret("DEEPSEEK_API_KEY"))
    deepseek_model: str = "deepseek-flash"  # or deepseek-v4-pro
    deepseek_url: str = "https://api.deepseek.com"
    # The bank's own model server, OpenAI-compatible (vLLM, LM Studio, llama.cpp, SGLang,
    # LiteLLM): its models come from <url>/models and are offered as "local:<id>".
    local_llm_url: str = ""  # e.g. http://127.0.0.1:8001/v1 (empty: none)
    local_llm_key: SecretStr | None = Field(None, validation_alias=_secret("LOCAL_LLM_KEY"))
    # Routing by complexity (agents/routing.py): a conversation with no model of its own
    # goes to `simple` for a short question and to `strong` for work of many steps. Both
    # empty (or one without its key): always the default model.
    route_simple_model: str = ""
    route_strong_model: str = ""
    # USD per million tokens, [in, out], by model id (agents/usage.py). A model not here
    # costs 0 (the bank's own and the PC's).
    model_prices: dict[str, list[float]] = {
        "deepseek-flash": [0.27, 1.10],
        "deepseek-v4-pro": [0.55, 2.19],
        "gemini-3.8-flash": [0.30, 2.50],
    }
    # monthly budgets in USD (0: none): every user, and by department (the admin's Uso tab
    # warns at 80% and over)
    usage_user_budget: float = 0
    usage_department_budgets: dict[str, float] = {}
    # How much of a conversation the model gets per answer.
    # Limits of one run of the agent (one answer, tools included).
    agent_max_steps: int = 8  # model calls: each round of tool calls is one more
    agent_max_seconds: float = 180
    agent_max_tokens: int = 200_000
    agent_stall_seconds: float = 120  # no piece from the model for this long: stop the answer
    # the tool rounds of one run sent to the model: above this, old results are summarised
    # (agents/compact.py; before that they are cut, always)
    agent_steps_chars: int = 100_000
    agent_fallbacks: int = 2  # other models to try when one fails (quota, credit, down...)
    # How often each user may run a tool (agents/rates.py): the defaults for everyone; the
    # administrator changes them for one user on the admin page (kept in the database).
    # 0: no limit. BAIO_TOOL_RATES='{"web_fetch": [20, 300]}' (per minute, per hour).
    tool_rate_per_minute: int = 30
    tool_rate_per_hour: int = 600
    tool_rates: dict[str, tuple[int, int]] = {
        "web_fetch": (20, 300),
        "web_search": (20, 300),
        "run_command": (10, 120),
        "run_builder": (3, 20),
        "send_agent": (5, 60),
        "use_connection": (20, 300),
    }
    chat_context_chars: int = 60_000  # recent messages sent with each question
    chat_fold_after: int = 40  # more unsummarised messages than this: fold the old ones
    chat_keep_recent: int = 20  # ...keeping this many as they are

    # ---------------------------------------------------------------- connectors (src/connectors)
    # The web app's address as the user's browser sees it: the OAuth sign-in comes back to
    # <public_url>/api/connectors/oauth/callback (the web app proxies /api to this server).
    public_url: str = "http://localhost:3000"
    # The OAuth app registrations, one per service, made by the administrator (Entra ID,
    # Google Cloud...): BAIO_OAUTH_CLIENTS='{"microsoft": {"id": "...", "secret": "...",
    # "tenant": "organizations"}, "google": {"id": "...", "secret": "..."}}'. Which
    # connectors each user connects is theirs to choose.
    oauth_clients: dict[str, dict[str, str]] = Field(
        default_factory=dict, validation_alias=_secret("OAUTH_CLIENTS")
    )
    connector_sync_minutes: int = 15  # how often each connected source is read again
    connector_pages_per_run: int = 20  # pages read in one job; the rest in the next one

    # ---------------------------------------------------------------- channels (src/chats/channels)
    # Talking to the BAIO outside the app. Each one is on when its keys are set; each user
    # links their own account with a pairing code (O meu agente → Canais).
    # Teams (Bot Framework): the bot's app registration; its messaging endpoint is
    # <public_url>/api/channels/teams/messages. Tenant "botframework.com" = multi-tenant.
    teams_app_id: str = ""
    teams_app_password: str = Field("", validation_alias=_secret("TEAMS_APP_PASSWORD"))
    teams_tenant: str = "botframework.com"
    # Telegram: the bot (BotFather) and the secret of its webhook
    # (<public_url>/api/channels/telegram/webhook, setWebhook with secret_token)
    telegram_bot_token: str = Field("", validation_alias=_secret("TELEGRAM_BOT_TOKEN"))
    telegram_bot_name: str = ""  # @name, said to the user when pairing
    telegram_secret: str = Field("", validation_alias=_secret("TELEGRAM_SECRET"))
    # WhatsApp Cloud API: the number's id, its token, the app's secret (signatures) and the
    # webhook's verify token (<public_url>/api/channels/whatsapp/webhook)
    whatsapp_phone_id: str = ""
    whatsapp_number: str = ""  # +244..., said to the user when pairing
    whatsapp_token: str = Field("", validation_alias=_secret("WHATSAPP_TOKEN"))
    whatsapp_app_secret: str = Field("", validation_alias=_secret("WHATSAPP_APP_SECRET"))
    whatsapp_verify_token: str = Field("", validation_alias=_secret("WHATSAPP_VERIFY_TOKEN"))
    # Slack: the BAIO's Slack app (bot token xoxb-, with chat:write, im:history,
    # app_mentions:read, files:read) and its signing secret; Events API request URL:
    # <public_url>/api/channels/slack/events (events: message.im, app_mention)
    slack_bot_token: str = Field("", validation_alias=_secret("SLACK_BOT_TOKEN"))
    slack_signing_secret: str = Field("", validation_alias=_secret("SLACK_SIGNING_SECRET"))
    # Discord: the application (id, public key) and its bot; Interactions endpoint URL:
    # <public_url>/api/channels/discord/interactions. The /baio command is registered on start.
    discord_app_id: str = ""
    discord_public_key: str = ""
    discord_bot_token: str = Field("", validation_alias=_secret("DISCORD_BOT_TOKEN"))
    # Email: the BAIO's own mailbox, read by IMAP and answered by SMTP
    # BAIO_CHANNEL_EMAIL='{"address": "baio@banco.ao", "imap_host": "...", "smtp_host": "...",
    # "smtp_port": 587, "user": "...", "password": "..."}'
    channel_email: dict = Field(default_factory=dict, validation_alias=_secret("CHANNEL_EMAIL"))
    channel_tick_s: float = 60.0  # how often the mailbox is read and notices are delivered
    # The other channels (chats/channels/others.py), each a JSON object:
    # Google Chat (an HTTP app; <public_url>/api/channels/google-chat/events): the project
    # number (the token's audience) and the service account that writes back
    #   GOOGLE_CHAT='{"project_number": "123", "service_account": {...the JSON key...}}'
    google_chat: dict = Field(default_factory=dict, validation_alias=_secret("GOOGLE_CHAT"))
    # SMS by Twilio (<public_url>/api/channels/sms/webhook; "url" if it is reached elsewhere)
    #   SMS_TWILIO='{"account_sid": "AC...", "auth_token": "...", "from": "+244..."}'
    sms_twilio: dict = Field(default_factory=dict, validation_alias=_secret("SMS_TWILIO"))

    # ---------------------------------------------------------------- memory
    # Facts about each user, extracted after every answer (Docs/PRD.md, "Memória").
    memory_enabled: bool = True
    memory_context_chars: int = 2_000  # facts sent with each question
    # a conversation quiet for this long, with this many new questions, gets one more
    # memory pass over all of them (agents/memory.py idle_sweep)
    memory_idle_min: int = 30
    memory_idle_turns: int = 6
    discovery_hour: int = 2  # procedures found across runs, once a night at this hour (-1: never)
    # Gemini embeddings (768 dimensions); without GEMINI_API_KEY, memory falls back to text search.
    embedding_model: str = "gemini-embedding-001"

    # ---------------------------------------------------------------- voice (Gemini Live)
    voice_model: str = "gemini-4-live"
    voice_name: str = ""  # a prebuilt voice ("Kore", "Charon"...); "" = the model's default
    voice_language: str = "pt-PT"
    # The voice persona, sent as its system instruction.
    persona_file: Path = Path("../agent/CLAUDE.md")

    # ---------------------------------------------------------------- classic voice (local)
    # Speech to text and text to speech on this server, without Google (uv sync --extra voice).
    # faster-whisper: tiny|base|small|medium|large-v3-turbo (bigger: better and slower)
    stt_model: str = "small"
    stt_device: str = "cpu"  # cpu | cuda
    stt_compute: str = "int8"  # int8 on cpu; float16 on cuda
    tts_voice: str = "pt_PT-tugão-medium"  # a Piper voice, downloaded on first use
    voice_models_dir: Path = Path("data/voices")

    # ---------------------------------------------------------------- the agent's work (J10-J14)
    # Each user's files on this server (a folder per conversation, project or agent).
    workspace_dir: Path = Path("data/workspace")
    workspace_quota_mb: int = 200  # per user
    # web_fetch: public pages only, at most this many bytes
    web_fetch_max_bytes: int = 2_000_000
    # run_command: in a throwaway container (docker), without network unless allowed
    sandbox_image: str = "python:3.12-slim"
    sandbox_timeout_s: int = 120
    sandbox_memory: str = "1g"
    sandbox_cpus: str = "1"
    sandbox_network: bool = False
    # Background agents (src/jobs): the worker in this process, and the limits
    worker_enabled: bool = True
    worker_poll_s: float = 2.0
    worker_concurrency: int = 3  # agents running at once in this process
    agents_per_user: int = 3  # running at once for one user
    background_max_steps: int = 40  # a background agent's limits (a chat answer has agent_max_*)
    background_max_seconds: float = 900
    background_max_tokens: int = 600_000
    # the administrator's models for the crew (jobs/crew.py), by member or by kind of work
    # (chat, code, research, pc): {"builder": "deepseek-chat", "research": "gemini-2.5-flash"}
    crew_models: dict[str, str] = {}
    timezone: str = "Africa/Luanda"  # scheduled jobs' hours are this clock's
    # The agents for complex tasks run on the server (agents/engines.py): an image with
    # Claude Code and/or Codex (backend/docker/engine.Dockerfile); empty: only on the users'
    # PCs. The keys come from the environment: ANTHROPIC_API_KEY, OPENAI_API_KEY.
    # the agent for complex tasks on the server (the cloud); on the PC the user decides
    engines_enabled: bool = True
    engine_image: str = ""
    server_engines: list[str] = ["claude", "codex"]  # the ones in the image
    engine_concurrency: int = 2  # engine containers at once per worker process
    engine_memory: str = "2g"
    engine_cpus: str = "2"
    builder_timeout_s: int = 900

    # ---------------------------------------------------------------- the stage (local PC)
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
    # More apps the BAIO never touches on a paired PC (executables or words in a window's
    # title), besides devices/safety.py HANDS_OFF: the bank's core system client, ...
    hands_off_extra: list[str] = []

    @classmethod
    def settings_customise_sources(
        cls,
        settings_cls: type[BaseSettings],
        init_settings: PydanticBaseSettingsSource,
        env_settings: PydanticBaseSettingsSource,
        dotenv_settings: PydanticBaseSettingsSource,
        file_secret_settings: PydanticBaseSettingsSource,
    ) -> tuple[PydanticBaseSettingsSource, ...]:
        config_file = os.environ.get("BAIO_CONFIG_FILE", "config.json")
        json_file = JsonConfigSettingsSource(settings_cls, config_file)
        return (init_settings, env_settings, dotenv_settings, json_file)


@lru_cache
def get_settings() -> Settings:
    return Settings()


SettingsDep = Annotated[Settings, Depends(get_settings)]
