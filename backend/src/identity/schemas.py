import datetime as dt
import re
import uuid
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from src.identity.enums import UserRole


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    username: str
    email: str
    full_name: str
    role: str


class UserSummary(UserResponse):
    """A user as the administrator sees them."""

    is_active: bool
    department: str = ""
    created_at: dt.datetime


class PatchUserRequest(BaseModel):
    role: UserRole | None = None
    is_active: bool | None = None
    department: str | None = Field(None, max_length=128)


VoiceMode = Literal["live", "classic", "auto"]
Effort = Literal["low", "medium", "high"]


Engine = Literal["auto", "claude", "codex", "none"]
EngineWhere = Literal["auto", "pc", "server"]


# Gemini Live's prebuilt voices and how each sounds (Google's list). "" in the settings: the
# server's (BAIO_VOICE_NAME, or the model's own). Charon is the one Eric's Jarvis talks with.
LIVE_VOICES: dict[str, str] = {
    "Zephyr": "viva", "Puck": "animada", "Charon": "informativa", "Kore": "firme",
    "Fenrir": "entusiasta", "Leda": "jovem", "Orus": "firme", "Aoede": "leve",
    "Callirrhoe": "descontraída", "Autonoe": "viva", "Enceladus": "sussurrada",
    "Iapetus": "clara", "Umbriel": "descontraída", "Algieba": "suave", "Despina": "suave",
    "Erinome": "clara", "Algenib": "rouca", "Rasalgethi": "informativa", "Laomedeia": "animada",
    "Achernar": "macia", "Alnilam": "firme", "Schedar": "estável", "Gacrux": "madura",
    "Pulcherrima": "direta", "Achird": "amigável", "Zubenelgenubi": "informal",
    "Vindemiatrix": "gentil", "Sadachbia": "alegre", "Sadaltager": "sabedora",
    "Sulafat": "calorosa",
}  # fmt: skip
JARVIS_VOICE = "Charon"


class CrewChoice(BaseModel):
    """The user's choice for one member of the crew (jobs/crew.py): its model and effort."""

    model: str | None = Field(None, max_length=64)
    effort: Effort | None = None


# the brief's sections, in their default order (src/brief/sources.py); agenda, inbox and
# tasks come from the connected accounts (src/connectors), when there are any
BRIEF_SECTIONS = ("agenda", "attention", "inbox", "tasks", "baio", "reminders", "weather", "news")
HOUR = r"^([01]\d|2[0-3]):[0-5]\d$"


class BriefSettings(BaseModel):
    """The day's brief (src/brief): when it is made, what it covers, how it is told."""

    enabled: bool = False  # made at `at` on `days`, with a notification
    at: str = Field("08:00", pattern=HOUR)
    days: list[Annotated[int, Field(ge=0, le=6)]] = Field(  # Monday 0
        default_factory=lambda: [0, 1, 2, 3, 4], max_length=7
    )
    timezone: str = Field("", max_length=64)  # "" = the server's (BAIO_TIMEZONE)
    sections: list[str] = Field(default_factory=lambda: list(BRIEF_SECTIONS), max_length=12)
    city: str = Field("", max_length=80)  # the weather's
    country: str = Field("AO", pattern=r"^[A-Z]{2}$")  # the public holidays'
    interests: list[Annotated[str, Field(min_length=2, max_length=40)]] = Field(
        default_factory=list, max_length=8
    )  # the news'
    spoken: bool = True  # also the spoken form (the voice reads it)
    call_me: str = Field("", max_length=40)  # "" = the first name
    on_first_chat: bool = False  # the day's first conversation starts from it
    on_unlock: bool = False  # desktop: told on the first opening or unlocking of the day
    evening: bool = False  # the end of the day: what got done, what moves to tomorrow
    evening_at: str = Field("18:00", pattern=HOUR)
    alerts: bool = True  # during the day: a meeting soon, an important email, an agent done
    quiet_from: str = Field("20:00", pattern=HOUR)  # "não incomodar": no toasts, no voice
    quiet_to: str = Field("08:00", pattern=HOUR)  # (still listed in the notifications)

    def quiet(self, local: dt.datetime) -> bool:
        """Is this local time inside the quiet hours (or are the alerts off)?"""
        if not self.alerts:
            return True
        now = local.strftime("%H:%M")
        if self.quiet_from == self.quiet_to:
            return False
        if self.quiet_from < self.quiet_to:
            return self.quiet_from <= now < self.quiet_to
        return now >= self.quiet_from or now < self.quiet_to

    @field_validator("sections")
    @classmethod
    def known_sections(cls, sections: list[str]) -> list[str]:
        if unknown := [s for s in sections if s not in BRIEF_SECTIONS]:
            raise ValueError(f"secções desconhecidas: {', '.join(unknown)}")
        return list(dict.fromkeys(sections))

    @field_validator("timezone")
    @classmethod
    def a_timezone(cls, tz: str) -> str:
        from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

        if tz:
            try:
                ZoneInfo(tz)
            except (ZoneInfoNotFoundError, ValueError) as e:
                raise ValueError("fuso horário desconhecido (ex.: Africa/Luanda)") from e
        return tz


class SettingsResponse(BaseModel):
    """A user's preferences, defaults included (GET /me/settings)."""

    # live: Gemini Live; classic: local speech recognition + the text agent + local voice
    # (no Google); auto: Live, and when it fails, offer classic
    voice_mode: VoiceMode = "auto"
    voice_name: str = ""  # the Live voice (LIVE_VOICES); "" = the server's
    wake_word: bool = False  # desktop only: listen for "olá BAIO" (off unless the user turns it on)
    wake_name: str = "BAIO"
    talk_shortcut: str = "ctrl+alt"  # desktop: hold to talk, tap for hands-free
    learn_skills: bool = True  # after a task that worked, propose a procedure to validate
    intro_done: bool = False  # the welcome chat was started (or skipped)
    tour_done: bool = False  # the first-run steps were seen (or skipped)
    # folders on the user's PC where the BAIO may write, move or delete files (after a yes)
    pc_folders: list[str] = Field(default_factory=list, max_length=10)
    # background agents: only when the user asks (ask), or also on its own for long work (auto)
    delegate: Literal["ask", "auto"] = "ask"
    crew: dict[str, CrewChoice] = Field(default_factory=dict)  # scout, builder... (jobs/crew.py)
    brief: BriefSettings = Field(default_factory=BriefSettings)
    # procedures switched off on O meu agente (by slug): the agent doesn't see them
    skills_off: list[Annotated[str, Field(max_length=48)]] = Field(
        default_factory=list, max_length=200
    )
    # the agent for complex tasks (agents/engines.py): whichever is installed, one, or none
    engine: Engine = "auto"
    engine_where: EngineWhere = "auto"  # on the PC (desktop app), the server, or the PC first
    # desktop only: the Ollama model on the user's PC the desktop's conversations use
    # (providers/pc.py, "pc:<name>"); "" = the server's models
    local_model: str = ""

    @model_validator(mode="before")
    @classmethod
    def old_morning_brief(cls, data):
        """Saved before the day's brief: morning_brief became brief.on_first_chat."""
        if isinstance(data, dict) and "morning_brief" in data and "brief" not in data:
            data = {**data, "brief": {"on_first_chat": bool(data["morning_brief"])}}
        return data


# words heard all the time, and other assistants' names: as a wake name they'd wake it by
# mistake (the desktop checks the same, desktop/src/lib/common/voice/wake.ts)
COMMON_WORDS = {
    "obrigado", "obrigada", "então", "pronto", "certo", "agora", "depois", "sempre", "nunca",
    "isto", "isso", "aquilo", "pessoal", "malta", "senhor", "senhora", "doutor", "doutora",
    "chefe", "amigo", "amiga", "hello", "there", "okay", "yeah", "thanks", "sorry", "right",
    "listen", "everyone", "siri", "alexa", "google", "cortana", "copilot", "gemini", "chatgpt",
    "claude", "jarvis",
}  # fmt: skip


# Folders the BAIO (and the agent for complex tasks, which reads everything in them) may
# never be given on a PC: a whole disk or home folder, the system, and where keys live.
# The desktop app checks the same on the real path (desktop/electron/device/files.mjs).
KEY_FOLDERS = {".ssh", ".gnupg", ".aws", ".azure", ".kube", ".docker", "appdata", "gcloud"}
WIDE_FOLDERS = re.compile(
    r"^(?:[a-z]:|/|/home/[^/]+|/users/[^/]+|[a-z]:/users/[^/]+|/root|"
    r"[a-z]:/windows|[a-z]:/program files(?: \(x86\))?|[a-z]:/programdata|"
    r"/etc|/usr|/bin|/sbin|/var|/system|/library|/applications)$"
)


def unsafe_folder(folder: str) -> str | None:
    """Why `folder` can't be authorized, or None."""
    path = folder.strip().replace("\\", "/").rstrip("/").lower() or "/"
    if WIDE_FOLDERS.match(path):
        return (
            f"{folder}: é largo demais (o disco, a pasta pessoal ou o sistema): escolhe uma "
            "pasta de trabalho"
        )
    if KEY_FOLDERS & set(path.split("/")):
        return f"{folder}: é onde ficam chaves e credenciais"
    return None


class PatchSettingsRequest(BaseModel):
    voice_mode: VoiceMode | None = None
    voice_name: str | None = None
    wake_word: bool | None = None
    wake_name: str | None = Field(None, pattern=r"^[A-Za-zÀ-ÿ]{4,20}$")
    talk_shortcut: str | None = Field(None, pattern=r"^[a-z]+(\+[a-z0-9]+){0,3}$")
    learn_skills: bool | None = None
    intro_done: bool | None = None
    tour_done: bool | None = None
    pc_folders: list[Annotated[str, Field(min_length=3, max_length=260)]] | None = Field(
        None, max_length=10
    )
    delegate: Literal["ask", "auto"] | None = None
    crew: dict[Annotated[str, Field(pattern=r"^[a-z]{3,16}$")], CrewChoice] | None = Field(
        None, max_length=10
    )
    brief: BriefSettings | None = None  # replaced whole
    skills_off: list[Annotated[str, Field(max_length=48)]] | None = Field(None, max_length=200)
    engine: Engine | None = None
    engine_where: EngineWhere | None = None
    local_model: str | None = Field(None, pattern=r"^([\w.:/-]{1,80})?$")

    @field_validator("pc_folders")
    @classmethod
    def safe_folders(cls, folders: list[str] | None) -> list[str] | None:
        for folder in folders or []:
            if why := unsafe_folder(folder):
                raise ValueError(why)
        return folders

    @field_validator("voice_name")
    @classmethod
    def a_live_voice(cls, name: str | None) -> str | None:
        if name and name not in LIVE_VOICES:
            raise ValueError("essa voz não existe no Gemini Live")
        return name

    @field_validator("wake_name")
    @classmethod
    def not_a_common_word(cls, name: str | None) -> str | None:
        if name and name.lower() in COMMON_WORDS:
            raise ValueError("essa palavra ouve-se muito (ou acorda outro assistente)")
        return name
