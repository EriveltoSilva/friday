"""The agent writes Markdown; each channel shows its own: Telegram's HTML, WhatsApp's and
Slack's marks, Discord's Markdown as it is, plain text for email and webhooks.

    render(channel, markdown) -> the text to send
"""

import html
import re

BOLD = re.compile(r"\*\*(.+?)\*\*|__(.+?)__", re.S)
ITALIC = re.compile(r"(?<![*\w])\*(?!\s)(.+?)(?<!\s)\*(?![*\w])")
LINK = re.compile(r"\[([^\]]+)\]\((https?://[^)\s]+)\)")
HEADING = re.compile(r"^#{1,6}\s+(.+)$", re.M)
CODE_BLOCK = re.compile(r"```(?:\w+)?\n?(.*?)```", re.S)
CODE = re.compile(r"`([^`\n]+)`")
BULLET = re.compile(r"^(\s*)[-*]\s+", re.M)


def _plain(text: str) -> str:
    text = CODE_BLOCK.sub(lambda m: m.group(1), text)
    text = CODE.sub(r"\1", text)
    text = LINK.sub(r"\1 (\2)", text)
    text = HEADING.sub(r"\1", text)
    text = BOLD.sub(lambda m: m.group(1) or m.group(2), text)
    text = ITALIC.sub(r"\1", text)
    return BULLET.sub(r"\1• ", text)


def _telegram(text: str) -> str:
    """Telegram's HTML (parse_mode=HTML): everything escaped, then the few tags it knows."""
    blocks: list[str] = []

    def keep(m):
        blocks.append(f"<pre>{html.escape(m.group(1).strip())}</pre>")
        return f"\x00{len(blocks) - 1}\x00"

    text = CODE_BLOCK.sub(keep, text)
    text = html.escape(text, quote=False)
    text = CODE.sub(r"<code>\1</code>", text)
    text = LINK.sub(lambda m: f'<a href="{html.escape(m.group(2))}">{m.group(1)}</a>', text)
    text = HEADING.sub(r"<b>\1</b>", text)
    text = BOLD.sub(lambda m: f"<b>{m.group(1) or m.group(2)}</b>", text)
    text = ITALIC.sub(r"<i>\1</i>", text)
    text = BULLET.sub(r"\1• ", text)
    return re.sub(r"\x00(\d+)\x00", lambda m: blocks[int(m.group(1))], text)


def _marks(text: str, link) -> str:
    """WhatsApp and Slack: *bold*, _italic_, ``` blocks kept."""
    text = LINK.sub(link, text)
    text = HEADING.sub(lambda m: f"\x01{m.group(1)}\x01", text)
    text = BOLD.sub(lambda m: f"\x01{m.group(1) or m.group(2)}\x01", text)  # apart from italics
    text = ITALIC.sub(r"_\1_", text)
    return BULLET.sub(r"\1• ", text).replace("\x01", "*")


def render(channel: str, text: str) -> str:
    if channel == "telegram":
        return _telegram(text)
    if channel == "whatsapp":
        return _marks(text, r"\1 (\2)")
    if channel == "slack":
        return _marks(text, r"<\2|\1>")
    if channel == "google_chat":
        return _marks(text, r"<\2|\1>")  # *bold*, _italic_, <url|text>, like Slack
    if channel in ("discord", "teams"):
        return text  # Markdown as it is
    return _plain(text)


def plain(text: str) -> str:
    return _plain(text)
