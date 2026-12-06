"""Voice notes (Telegram, WhatsApp, Slack, Discord): fetched from the channel and written
down, so the BAIO answers them like a written message. Gemini when the server has its key;
else Whisper on this server (`--extra voice`); else the user is asked to write.

    fetch(settings, channel, audio) -> (bytes, mime)
    transcribe(settings, data, mime) -> text ("" when nothing could be heard)
"""

import logging

from src.chats.channels import adapters
from src.core.config import Settings

log = logging.getLogger(__name__)
MAX_BYTES = 20 * 1024 * 1024


class NoEars(Exception):
    """This server can't write voice notes down."""


async def fetch(settings: Settings, channel: str, audio: dict) -> tuple[bytes, str]:
    async with adapters.client() as c:
        if channel == "telegram":
            base = f"https://api.telegram.org/bot{settings.telegram_bot_token}"
            info = (await c.get(f"{base}/getFile", params={"file_id": audio["id"]})).json()
            path = (info.get("result") or {}).get("file_path", "")
            r = await c.get(
                f"https://api.telegram.org/file/bot{settings.telegram_bot_token}/{path}"
            )
        elif channel == "whatsapp":
            head = {"Authorization": f"Bearer {settings.whatsapp_token}"}
            info = (
                await c.get(f"https://graph.facebook.com/v21.0/{audio['id']}", headers=head)
            ).json()
            r = await c.get(info.get("url", ""), headers=head)
        elif channel == "slack":
            head = {"Authorization": f"Bearer {settings.slack_bot_token}"}
            r = await c.get(audio["url"], headers=head)
        else:  # discord: the attachment's own address
            r = await c.get(audio["url"])
    if r.status_code >= 300 or not r.content:
        raise adapters.ChannelError("não consegui buscar a nota de voz")
    if len(r.content) > MAX_BYTES:
        raise adapters.ChannelError("a nota de voz é grande demais")
    return r.content, audio.get("mime") or r.headers.get("content-type", "audio/ogg")


async def transcribe(settings: Settings, data: bytes, mime: str) -> str:
    if settings.gemini_api_key:
        from src.agents.providers import gemini

        return await gemini.transcribe(settings, data, mime.split(";")[0])
    try:
        from src.voice import local

        return await local.transcribe_note(settings, data)
    except ImportError as e:  # faster-whisper not installed here
        raise NoEars() from e
