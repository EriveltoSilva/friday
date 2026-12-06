"""Microsoft 365 through Microsoft Graph: Outlook (mail), Calendar, To Do, OneDrive and
SharePoint (files), contacts. Reading is free; acting (a reply draft, answering an
invitation, completing a task) runs only after the user's yes (agents/tools/mydata.py).

    fetch(api, source, cursor) -> Page
    draft_reply(api, item, text), answer_meeting(api, item, response, comment),
    complete_task(api, item)

Mail, files and contacts are read with delta links (only what changed since the last
time); the calendar is a window (7 days back, 60 ahead) and To Do the open tasks, read
whole each time (`full`).
"""

import datetime as dt

from src.connectors.http import Api, Doc, Page, when

BASE = "https://graph.microsoft.com/v1.0"
UTC = {"Prefer": 'outlook.timezone="UTC", outlook.body-content-type="text"'}
FIRST_DAYS = 30  # mail read the first time: the last month
WINDOW = (7, 60)  # calendar: days back, days ahead
MAX_BODY = 20_000
MAIL_FIELDS = (
    "subject,from,toRecipients,ccRecipients,receivedDateTime,body,bodyPreview,importance,"
    "isRead,webLink,conversationId,flag"
)


def api(token: str) -> Api:
    return Api(token, BASE, UTC)


def _address(a: dict | None) -> str:
    e = (a or {}).get("emailAddress") or {}
    return e.get("name") or e.get("address") or ""


def _when(v: dict | None) -> dt.datetime | None:
    return when((v or {}).get("dateTime"))


def mail(m: dict) -> Doc:
    if "@removed" in m:
        return Doc(ref=m["id"], kind="email", deleted=True)
    sender = (m.get("from") or {}).get("emailAddress") or {}
    return Doc(
        ref=m["id"],
        kind="email",
        title=m.get("subject") or "(sem assunto)",
        body=((m.get("body") or {}).get("content") or m.get("bodyPreview") or "")[:MAX_BODY],
        who=sender.get("name") or sender.get("address") or "",
        people=[_address(r) for r in (m.get("toRecipients") or []) + (m.get("ccRecipients") or [])],
        at=when(m.get("receivedDateTime")),
        url=m.get("webLink") or "",
        meta={
            "from": sender.get("address", ""),
            "thread": m.get("conversationId", ""),
            "unread": not m.get("isRead", False),
            "flagged": (m.get("flag") or {}).get("flagStatus") == "flagged",
        },
        important=m.get("importance") == "high",
        done=bool(m.get("isRead")),
    )


def event(e: dict) -> Doc:
    if "@removed" in e:
        return Doc(ref=e["id"], kind="event", deleted=True)
    return Doc(
        ref=e["id"],
        kind="event",
        title=e.get("subject") or "(sem título)",
        body=(e.get("bodyPreview") or "")[:4000],
        who=_address(e.get("organizer")),
        people=[_address(a) for a in e.get("attendees") or []],
        at=_when(e.get("start")),
        ends_at=_when(e.get("end")),
        url=e.get("webLink") or "",
        meta={
            "location": (e.get("location") or {}).get("displayName", ""),
            "online": (e.get("onlineMeeting") or {}).get("joinUrl", ""),
            "response": (e.get("responseStatus") or {}).get("response", ""),
            "organizer": bool(e.get("isOrganizer")),
            "all_day": bool(e.get("isAllDay")),
            "cancelled": bool(e.get("isCancelled")),
        },
        important=e.get("importance") == "high",
    )


def task(t: dict, lst: dict) -> Doc:
    return Doc(
        ref=f"{lst['id']}/{t['id']}",
        kind="task",
        title=t.get("title") or "(sem título)",
        body=((t.get("body") or {}).get("content") or "")[:4000],
        at=_when(t.get("dueDateTime")),
        meta={"list": lst.get("displayName", ""), "status": t.get("status", "")},
        important=t.get("importance") == "high",
        done=t.get("status") == "completed",
    )


def file(f: dict) -> Doc | None:
    if "deleted" in f or "@removed" in f:
        return Doc(ref=f["id"], kind="file", deleted=True)
    if "file" not in f:
        return None  # folders
    path = ((f.get("parentReference") or {}).get("path") or "").split(":", 1)[-1]
    return Doc(
        ref=f["id"],
        kind="file",
        title=f.get("name", ""),
        body=f"{path}/{f.get('name', '')}",
        who=((f.get("lastModifiedBy") or {}).get("user") or {}).get("displayName", ""),
        at=when(f.get("lastModifiedDateTime")),
        url=f.get("webUrl") or "",
        meta={
            "path": path,
            "size": f.get("size", 0),
            "type": (f.get("file") or {}).get("mimeType", ""),
        },
    )


def contact(c: dict) -> Doc:
    if "@removed" in c:
        return Doc(ref=c["id"], kind="contact", deleted=True)
    emails = [e.get("address", "") for e in c.get("emailAddresses") or []]
    phones = [*(c.get("businessPhones") or []), c.get("mobilePhone") or ""]
    bits = [", ".join(emails), ", ".join(p for p in phones if p), c.get("companyName") or "",
            c.get("jobTitle") or ""]  # fmt: skip
    return Doc(
        ref=c["id"],
        kind="contact",
        title=c.get("displayName") or "",
        body=" · ".join(b for b in bits if b),
        people=emails,
        meta={"emails": emails, "company": c.get("companyName") or ""},
    )


def _delta_page(body: dict, docs: list[Doc]) -> Page:
    if "@odata.nextLink" in body:
        return Page(docs, body["@odata.nextLink"], more=True)
    return Page(docs, body.get("@odata.deltaLink"))


async def fetch(api: Api, source: str, cursor: str | None) -> Page:
    now = dt.datetime.now(dt.UTC)
    if source == "mail":
        if cursor:
            body = await api.get(cursor)
        else:
            since = (now - dt.timedelta(days=FIRST_DAYS)).strftime("%Y-%m-%dT%H:%M:%SZ")
            body = await api.get(
                "/me/mailFolders/inbox/messages/delta",
                **{"$select": MAIL_FIELDS, "$filter": f"receivedDateTime ge {since}", "$top": 50},
            )
        return _delta_page(body, [mail(m) for m in body.get("value", [])])
    if source == "files":
        body = await api.get(cursor or "/me/drive/root/delta")
        return _delta_page(body, [d for f in body.get("value", []) if (d := file(f))])
    if source == "contacts":
        body = await api.get(cursor or "/me/contacts/delta")
        return _delta_page(body, [contact(c) for c in body.get("value", [])])
    if source == "calendar":
        if cursor:  # a next page of this window
            body = await api.get(cursor)
        else:
            body = await api.get(
                "/me/calendarView",
                startDateTime=(now - dt.timedelta(days=WINDOW[0])).isoformat(),
                endDateTime=(now + dt.timedelta(days=WINDOW[1])).isoformat(),
                **{"$top": 100, "$orderby": "start/dateTime"},
            )
        docs = [event(e) for e in body.get("value", [])]
        if "@odata.nextLink" in body:
            return Page(docs, body["@odata.nextLink"], more=True, full=True)
        return Page(docs, None, full=True)
    if source == "tasks":
        docs = []
        for lst in (await api.get("/me/todo/lists")).get("value", []):
            found = await api.get(
                f"/me/todo/lists/{lst['id']}/tasks",
                **{"$filter": "status ne 'completed'", "$top": 100},
            )
            docs += [task(t, lst) for t in found.get("value", [])]
        return Page(docs, None, full=True)
    raise ValueError(f"fonte desconhecida: {source}")


# --- acting (always after the user's yes) ---------------------------------------------


async def draft_reply(api: Api, ref: str, text: str) -> dict:
    """A reply in the drafts, with the text: the user reviews it and sends it from Outlook."""
    draft = await api.post(f"/me/messages/{ref}/createReply", {"comment": text})
    return {
        "draft": draft.get("id", ""),
        "url": draft.get("webLink", ""),
        "where": "Rascunhos do Outlook",
    }


async def answer_meeting(api: Api, ref: str, response: str, comment: str = "") -> dict:
    verb = {"accept": "accept", "tentative": "tentativelyAccept", "decline": "decline"}[response]
    await api.post(f"/me/events/{ref}/{verb}", {"sendResponse": True, "comment": comment})
    return {"answered": response}


async def complete_task(api: Api, ref: str) -> dict:
    list_id, task_id = ref.split("/", 1)
    await api.patch(f"/me/todo/lists/{list_id}/tasks/{task_id}", {"status": "completed"})
    return {"completed": True}
