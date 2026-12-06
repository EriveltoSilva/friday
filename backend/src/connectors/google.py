"""Google: Gmail, Calendar, Tasks, Drive and Contacts, with one consent for the five.
Reading is free; acting (a reply draft, answering an invitation, completing a task) runs
only after the user's yes.

    fetch(api, source, cursor) -> Page
    draft_reply(api, ref, text), answer_meeting(api, ref, response, comment),
    complete_task(api, ref)

Gmail is read by history (the history id as cursor: only what changed); the first time,
the last month's inbox. Calendar (a window), tasks, Drive (the recently changed files)
and contacts are read whole each time (`full`), a page at a time.
"""

import base64
import datetime as dt
import re
from email.message import EmailMessage
from email.utils import parseaddr

from src.connectors.http import Api, ConnectorError, Doc, Page, when

GMAIL = "https://gmail.googleapis.com/gmail/v1/users/me"
CALENDAR = "https://www.googleapis.com/calendar/v3"
TASKS = "https://tasks.googleapis.com/tasks/v1"
DRIVE = "https://www.googleapis.com/drive/v3"
PEOPLE = "https://people.googleapis.com/v1"
FIRST_DAYS = 30
WINDOW = (7, 60)
MAX_FILES = 300
MAX_BODY = 20_000


def api(token: str) -> Api:
    return Api(token)


def _headers(msg: dict) -> dict[str, str]:
    return {h["name"].lower(): h["value"] for h in (msg.get("payload") or {}).get("headers", [])}


def _part(part: dict, mime: str) -> str:
    """The first part of this type, anywhere in the MIME tree, decoded."""
    if part.get("mimeType") == mime and (part.get("body") or {}).get("data"):
        return base64.urlsafe_b64decode(part["body"]["data"] + "==").decode("utf-8", "replace")
    return next((t for p in part.get("parts") or [] if (t := _part(p, mime))), "")


def _text(part: dict) -> str:
    """The message's plain text, or its HTML without tags."""
    if plain := _part(part, "text/plain"):
        return plain
    html = _part(part, "text/html")
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html)).strip()


def mail(msg: dict) -> Doc:
    h = _headers(msg)
    name, address = parseaddr(h.get("from", ""))
    labels = set(msg.get("labelIds") or [])
    people = [
        parseaddr(a)[1] for a in (h.get("to", "") + "," + h.get("cc", "")).split(",") if a.strip()
    ]
    at = dt.datetime.fromtimestamp(int(msg.get("internalDate", "0")) / 1000, dt.UTC)
    return Doc(
        ref=msg["id"],
        kind="email",
        title=h.get("subject") or "(sem assunto)",
        body=(_text(msg.get("payload") or {}) or msg.get("snippet", ""))[:MAX_BODY],
        who=name or address,
        people=people,
        at=at,
        url=f"https://mail.google.com/mail/u/0/#all/{msg.get('threadId', '')}",
        meta={
            "from": address,
            "thread": msg.get("threadId", ""),
            "unread": "UNREAD" in labels,
            "message_id": h.get("message-id", ""),
            "subject": h.get("subject", ""),
        },
        important="IMPORTANT" in labels or "STARRED" in labels,
        done="UNREAD" not in labels,
    )


async def _messages(api: Api, ids: list[str]) -> list[Doc]:
    docs = []
    for mid in ids:
        try:
            docs.append(mail(await api.get(f"{GMAIL}/messages/{mid}", format="full")))
        except ConnectorError as e:
            if "404" not in str(e):
                raise
            docs.append(Doc(ref=mid, kind="email", deleted=True))
    return docs


async def _gmail(api: Api, cursor: str | None) -> Page:
    """cursor: "h:<historyId>" (changes since) or "p:<historyId>:<pageToken>" (first read,
    mid-way: the history id to carry on from once it ends)."""
    if cursor and cursor.startswith("h:"):
        try:
            body = await api.get(
                f"{GMAIL}/history", startHistoryId=cursor[2:], historyTypes="messageAdded"
            )
        except ConnectorError as e:
            if "404" not in str(e):
                raise
            return await _gmail(api, None)  # too old: read again from the start
        added = [
            m["message"]["id"] for h in body.get("history", []) for m in h.get("messagesAdded", [])
        ]
        docs = await _messages(api, list(dict.fromkeys(added)))
        if body.get("nextPageToken"):
            return Page(docs, cursor, more=True)
        return Page(docs, f"h:{body.get('historyId', cursor[2:])}")
    history, token = "", None
    if cursor and cursor.startswith("p:"):
        history, _, token = cursor[2:].partition(":")
    else:
        history = str((await api.get(f"{GMAIL}/profile")).get("historyId", ""))
    found = await api.get(
        f"{GMAIL}/messages", q=f"in:inbox newer_than:{FIRST_DAYS}d", maxResults=50, pageToken=token
    )
    docs = await _messages(api, [m["id"] for m in found.get("messages", [])])
    if found.get("nextPageToken"):
        return Page(docs, f"p:{history}:{found['nextPageToken']}", more=True)
    return Page(docs, f"h:{history}")


def event(e: dict) -> Doc:
    start, end = e.get("start") or {}, e.get("end") or {}
    me = next((a for a in e.get("attendees") or [] if a.get("self")), {})
    return Doc(
        ref=e["id"],
        kind="event",
        title=e.get("summary") or "(sem título)",
        body=(e.get("description") or "")[:4000],
        who=(e.get("organizer") or {}).get("displayName")
        or (e.get("organizer") or {}).get("email", ""),
        people=[a.get("displayName") or a.get("email", "") for a in e.get("attendees") or []],
        at=when(start.get("dateTime") or start.get("date")),
        ends_at=when(end.get("dateTime") or end.get("date")),
        url=e.get("htmlLink") or "",
        meta={
            "location": e.get("location", ""),
            "online": e.get("hangoutLink", ""),
            "response": me.get("responseStatus", ""),
            "all_day": "date" in start,
            "organizer": bool((e.get("organizer") or {}).get("self")),
            "cancelled": e.get("status") == "cancelled",
        },
        deleted=e.get("status") == "cancelled",
    )


def task(t: dict, lst: dict) -> Doc:
    return Doc(
        ref=f"{lst['id']}/{t['id']}",
        kind="task",
        title=t.get("title") or "(sem título)",
        body=(t.get("notes") or "")[:4000],
        at=when(t.get("due")),
        url=t.get("webViewLink") or "",
        meta={"list": lst.get("title", ""), "status": t.get("status", "")},
        done=t.get("status") == "completed",
    )


def file(f: dict) -> Doc:
    owner = (f.get("lastModifyingUser") or {}).get("displayName", "")
    return Doc(
        ref=f["id"],
        kind="file",
        title=f.get("name", ""),
        body=f.get("name", ""),
        who=owner,
        at=when(f.get("modifiedTime")),
        url=f.get("webViewLink") or "",
        meta={"type": f.get("mimeType", ""), "size": int(f.get("size") or 0)},
    )


def contact(p: dict) -> Doc:
    names = p.get("names") or [{}]
    emails = [e.get("value", "") for e in p.get("emailAddresses") or []]
    phones = [n.get("value", "") for n in p.get("phoneNumbers") or []]
    org = (p.get("organizations") or [{}])[0]
    bits = [", ".join(emails), ", ".join(phones), org.get("name", ""), org.get("title", "")]
    return Doc(
        ref=p.get("resourceName", ""),
        kind="contact",
        title=names[0].get("displayName", ""),
        body=" · ".join(b for b in bits if b),
        people=emails,
        meta={"emails": emails, "company": org.get("name", "")},
    )


async def fetch(api: Api, source: str, cursor: str | None) -> Page:
    now = dt.datetime.now(dt.UTC)
    if source == "mail":
        return await _gmail(api, cursor)
    if source == "calendar":
        body = await api.get(
            f"{CALENDAR}/calendars/primary/events",
            timeMin=(now - dt.timedelta(days=WINDOW[0])).isoformat(),
            timeMax=(now + dt.timedelta(days=WINDOW[1])).isoformat(),
            singleEvents="true", orderBy="startTime", maxResults=250, pageToken=cursor,
        )  # fmt: skip
        docs = [event(e) for e in body.get("items", [])]
        return Page(docs, body.get("nextPageToken"), more="nextPageToken" in body, full=True)
    if source == "tasks":
        docs = []
        for lst in (await api.get(f"{TASKS}/users/@me/lists")).get("items", []):
            found = await api.get(
                f"{TASKS}/lists/{lst['id']}/tasks", showCompleted="false", maxResults=100
            )
            docs += [task(t, lst) for t in found.get("items", [])]
        return Page(docs, None, full=True)
    if source == "files":  # the most recently changed, up to MAX_FILES (cursor "page|token")
        page, _, token = (cursor or "0|").partition("|")
        body = await api.get(
            f"{DRIVE}/files",
            orderBy="modifiedTime desc", pageSize=100, pageToken=token or None,
            q="trashed = false",
            fields="nextPageToken,files(id,name,mimeType,modifiedTime,webViewLink,size,lastModifyingUser)",
        )  # fmt: skip
        docs = [file(f) for f in body.get("files", [])]
        more = bool(body.get("nextPageToken")) and (int(page) + 1) * 100 < MAX_FILES
        return Page(docs, f"{int(page) + 1}|{body['nextPageToken']}" if more else None, more, True)
    if source == "contacts":
        body = await api.get(
            f"{PEOPLE}/people/me/connections",
            personFields="names,emailAddresses,phoneNumbers,organizations",
            pageSize=500, pageToken=cursor,
        )  # fmt: skip
        docs = [contact(p) for p in body.get("connections", [])]
        return Page(docs, body.get("nextPageToken"), more="nextPageToken" in body, full=True)
    raise ValueError(f"fonte desconhecida: {source}")


# --- acting (always after the user's yes) ---------------------------------------------


async def draft_reply(api: Api, ref: str, text: str) -> dict:
    """A reply in the Gmail drafts, in the same thread: the user reviews it and sends it."""
    original = await api.get(f"{GMAIL}/messages/{ref}", format="metadata")
    h = _headers(original)
    msg = EmailMessage()
    msg["To"] = h.get("reply-to") or h.get("from", "")
    subject = h.get("subject", "")
    msg["Subject"] = subject if subject.lower().startswith("re:") else f"Re: {subject}"
    if h.get("message-id"):
        msg["In-Reply-To"] = msg["References"] = h["message-id"]
    msg.set_content(text)
    raw = base64.urlsafe_b64encode(msg.as_bytes()).decode()
    draft = await api.post(
        f"{GMAIL}/drafts", {"message": {"raw": raw, "threadId": original.get("threadId")}}
    )
    return {"draft": draft.get("id", ""), "where": "Rascunhos do Gmail"}


async def answer_meeting(api: Api, ref: str, response: str, comment: str = "") -> dict:
    status = {"accept": "accepted", "tentative": "tentative", "decline": "declined"}[response]
    event_url = f"{CALENDAR}/calendars/primary/events/{ref}"
    e = await api.get(event_url)
    attendees = [
        {**a, "responseStatus": status, **({"comment": comment} if comment else {})}
        if a.get("self")
        else a
        for a in e.get("attendees") or []
    ]
    await api.request(
        "PATCH", event_url, params={"sendUpdates": "all"}, json={"attendees": attendees}
    )
    return {"answered": response}


async def complete_task(api: Api, ref: str) -> dict:
    list_id, task_id = ref.split("/", 1)
    await api.patch(f"{TASKS}/lists/{list_id}/tasks/{task_id}", {"status": "completed"})
    return {"completed": True}
