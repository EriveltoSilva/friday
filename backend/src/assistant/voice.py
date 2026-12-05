"""The assistant's voice: Gemini Live, spoken to directly from the browser.

  browser --POST /voice/token--> here: a one-use, short-lived token
  browser ==WebSocket + token==> Gemini Live (audio both ways)

The API key never leaves this server. The token can open ONE session,
within one minute, and dies after 30. Everything that defines the
assistant (model, persona, voice, language, tools) is locked into the
token here, so the browser can't change who it talks to; the browser
only adds the session-resumption handle when it reconnects.

The tools are declared here and carried out by the browser (it owns the
stage, the explorer and desktop mode); the names must match the
`tools` switch in frontend/lib/stage/engine.ts.
"""

import datetime as dt
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from google import genai
from google.genai import errors
from pydantic import BaseModel

from assistant.config import Settings, get_settings
from assistant.files import find_places

router = APIRouter(prefix="/voice", tags=["voice"])

SESSION_TTL = dt.timedelta(minutes=30)  # messages can flow this long on one token
START_TTL = dt.timedelta(minutes=1)  # the session must open within this


def _tool(name: str, description: str, **params: str) -> dict:
    """A function declaration whose parameters are all required strings."""
    decl: dict = {"name": name, "description": description, "behavior": "BLOCKING"}
    if params:
        decl["parameters"] = {
            "type": "OBJECT",
            "properties": {k: {"type": "STRING", "description": v} for k, v in params.items()},
            "required": list(params),
        }
    return decl


TOOLS = [
    _tool(
        "open_path",
        "Abre uma pasta ou ficheiro no ecrã (no explorador de ficheiros do palco).",
        path="caminho absoluto Linux ou Windows (C:\\...), ou ~ para a pasta pessoal",
    ),
    _tool(
        "list_folder",
        "Lista o conteúdo de uma pasta, para saberes o que lá está antes de abrir ou ler.",
        path="caminho absoluto da pasta",
    ),
    _tool(
        "read_file",
        "Lê o texto de um ficheiro (texto, código, markdown) para o resumires ou responderes.",
        path="caminho absoluto do ficheiro",
    ),
    _tool(
        "show_card",
        "Mostra um cartão em destaque no centro do ecrã (um resumo, uma lista, um número).",
        title="título curto",
        body="o texto do cartão",
    ),
    _tool("clear_screen", "Limpa o ecrã: tira tudo o que está no palco."),
    _tool(
        "press_keys",
        "Carrega numa combinação de teclas no computador do utilizador (Windows).",
        keys="ex.: ctrl+c, alt+tab, win+d, enter, ctrl+shift+t",
    ),
    _tool(
        "type_text",
        "Escreve texto no computador, onde estiver o cursor (num documento, numa pesquisa).",
        text="o texto a escrever",
    ),
    _tool(
        "desktop_mode",
        "Liga ou desliga o modo computador, em que a mão do utilizador controla o rato.",
        on="'sim' para ligar, 'não' para desligar",
    ),
    _tool(
        "end_conversation",
        "Termina a conversa de voz, quando o utilizador se despede ou diz que é tudo.",
    ),
]


def system_instruction(settings: Settings) -> str:
    try:
        persona = settings.persona_file.read_text()
    except OSError:
        persona = "És o Jarvis, um assistente pessoal. Responde em português de Portugal."
    places = "; ".join(f"{p.title}: {p.path}" for p in find_places(settings.files_root))
    return (
        f"{persona}\n\n"
        "## O que consegues fazer\n"
        "Tens ferramentas para abrir e ler ficheiros, mostrar coisas no ecrã e usar o "
        "teclado do computador. Usa-as em vez de descrever o que farias. Antes de uma "
        "ação que muda alguma coisa (carregar teclas, escrever), diz numa frase o que vais "
        "fazer. Depois de ler um ficheiro, resume em poucas frases faladas.\n"
        f"Pastas do utilizador: {places}. O computador é Windows com WSL: os discos do "
        "Windows estão em /mnt/c e os caminhos C:\\... também funcionam."
    )


def live_config(settings: Settings) -> dict:
    speech: dict = {"language_code": settings.voice_language}
    if settings.voice_name:
        speech["voice_config"] = {"prebuilt_voice_config": {"voice_name": settings.voice_name}}
    return {
        "response_modalities": ["AUDIO"],
        "speech_config": speech,
        "system_instruction": system_instruction(settings),
        "tools": [{"function_declarations": TOOLS}],
        "input_audio_transcription": {},
        "output_audio_transcription": {},
        # no time limit: old turns are summarised away instead of ending the session
        "context_window_compression": {"sliding_window": {}},
        # fastest first word; blocking tools need MINIMAL on gemini-4-live
        "thinking_config": {"thinking_level": "MINIMAL"},
    }


class Token(BaseModel):
    token: str
    model: str
    expires: dt.datetime


@router.post("/token")
def create_token(settings: Annotated[Settings, Depends(get_settings)]) -> Token:
    if not settings.gemini_api_key:
        raise HTTPException(501, "falta a GEMINI_API_KEY no backend/.env")
    client = genai.Client(
        api_key=settings.gemini_api_key.get_secret_value(),
        http_options={"api_version": "v1beta"},
    )
    now = dt.datetime.now(tz=dt.UTC)
    try:
        token = client.auth_tokens.create(
            config={
                "uses": 1,
                "expire_time": now + SESSION_TTL,
                "new_session_expire_time": now + START_TTL,
                "live_connect_constraints": {
                    "model": settings.voice_model,
                    "config": live_config(settings),
                },
                # lock exactly what we set; the browser may still add the
                # session-resumption handle when it reconnects
                "lock_additional_fields": [],
            }
        )
    except errors.APIError as e:
        raise HTTPException(502, f"Gemini recusou o token: {e.message}") from e
    return Token(token=token.name, model=settings.voice_model, expires=now + SESSION_TTL)
