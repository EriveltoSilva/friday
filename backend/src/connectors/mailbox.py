"""Email by IMAP (OpenJarvis' imap.py and gmail_imap.py): any provider, Gmail and personal
Outlook with an app password. The work Outlook is Graph (graph.py).

    api(secret, options)            -> Box (host, email, password)
    check(secret, options)          the server is public and the login works
    fetch(box, "mail", cursor)      -> Page: the newest INBOX messages since the cursor

The cursor is "<uidvalidity>:<last uid>"; the first read takes the last FIRST_DAYS days.
imaplib blocks: each step runs in a thread (asyncio.to_thread), the worker stays free.
"""

import asyncio
import contextlib
import datetime as dt
import email
import email.header
import email.utils
import imaplib
import re
from dataclasses import dataclass
from email.message import Message

from src.connectors.http import ConnectorError, Doc, Page, Reconnect
from src.core.addresses import public_host

PORT = 993
FIRST_DAYS = 30
BATCH = 50
MAX_BODY = 20_000
IMAP = imaplib.IMAP4_SSL  # tests: a fake


@dataclass
class Box:
    host: str
    user: str
    password: str


def api(secret: dict, options: dict) -> Box:
    return Box(options.get("host", ""), options.get("email", ""), secret.get("password", ""))


def _decode(value: str | None) -> str:
    if not value:
        return ""
    return str(email.header.make_header(email.header.decode_header(value)))


def _text(msg: Message) -> str:
    """The plain-text part (or the HTML one without its tags)."""
    html = ""
    for part in msg.walk() if msg.is_multipart() else [msg]:
        if part.get_content_maintype() != "text" or part.get_filename():
            continue
        payload = part.get_payload(decode=True) or b""
        text = payload.decode(part.get_content_charset() or "utf-8", "replace")
        if part.get_content_subtype() == "plain":
            return text[:MAX_BODY]
        html = html or re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", html)[:MAX_BODY]


def mail(uid: str, raw: bytes, flags: bytes, host: str) -> Doc:
    msg = email.message_from_bytes(raw)
    name, address = email.utils.parseaddr(_decode(msg.get("From")))
    people = [a for _, a in email.utils.getaddresses([_decode(msg.get(h)) for h in ("To", "Cc")])]
    try:
        at = email.utils.parsedate_to_datetime(msg.get("Date", ""))
        at = at if at.tzinfo else at.replace(tzinfo=dt.UTC)
    except (TypeError, ValueError):
        at = None
    seen = b"\\Seen" in flags
    return Doc(
        ref=uid, kind="email", title=_decode(msg.get("Subject")) or "(sem assunto)",
        body=_text(msg), who=name or address, people=[p for p in people if p], at=at,
        meta={"from": address, "unread": not seen, "flagged": b"\\Flagged" in flags,
              "thread": msg.get("Message-ID", ""), "host": host},
        important=b"\\Flagged" in flags, done=seen,
    )  # fmt: skip


def _login(box: Box) -> imaplib.IMAP4:
    try:
        conn = IMAP(box.host, PORT, timeout=30)
    except OSError as e:
        raise ConnectorError(f"não consegui chegar a {box.host}") from e
    try:
        conn.login(box.user, box.password)
    except imaplib.IMAP4.error as e:
        conn.shutdown()
        raise Reconnect("o servidor recusou o email ou a palavra-passe") from e
    return conn


def _read(box: Box, cursor: str | None) -> Page:
    conn = _login(box)
    try:
        status, _ = conn.select("INBOX", readonly=True)
        if status != "OK":
            raise ConnectorError("não consegui abrir a caixa de entrada")
        validity = (conn.response("UIDVALIDITY")[1] or [b"0"])[0].decode()
        known, _, last = (cursor or "").partition(":")
        if known == validity and last:
            _, found = conn.uid("SEARCH", None, f"UID {int(last) + 1}:*")
        else:  # the first time, or the mailbox was rebuilt: the last days again
            since = (dt.date.today() - dt.timedelta(days=FIRST_DAYS)).strftime("%d-%b-%Y")
            _, found = conn.uid("SEARCH", None, f"SINCE {since}")
            last = "0"
        uids = [u for u in (found[0] or b"").split() if int(u) > int(last or 0)]
        batch, more = uids[:BATCH], len(uids) > BATCH
        docs = []
        for uid in batch:
            _, parts = conn.uid("FETCH", uid, "(FLAGS BODY.PEEK[])")
            head, raw = next(((p[0], p[1]) for p in parts if isinstance(p, tuple)), (b"", b""))
            found_flags = re.search(rb"FLAGS \(([^)]*)\)", head)
            flags = found_flags.group(1) if found_flags else b""
            docs.append(mail(uid.decode(), raw, flags, box.host))
        top = batch[-1].decode() if batch else last
        return Page(docs, f"{validity}:{top}", more)
    finally:
        with contextlib.suppress(imaplib.IMAP4.error, OSError):
            conn.logout()


async def _public(box: Box) -> None:
    if not box.host or await public_host(box.host, PORT) is not True:
        raise ConnectorError("esse servidor de email não é um endereço público")


async def check(secret: dict, options: dict) -> None:
    box = api(secret, options)
    await _public(box)
    conn = await asyncio.to_thread(_login, box)
    await asyncio.to_thread(conn.logout)


async def fetch(box: Box, source: str, cursor: str | None) -> Page:
    await _public(box)
    return await asyncio.to_thread(_read, box, cursor)
