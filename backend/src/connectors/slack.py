"""Slack (OpenJarvis' slack_connector.py): the messages the user sees, in channels and
direct conversations, with a user token (xoxp-): a bot token can't see the DMs.

    api(secret, options) / check(secret, options) -> who / fetch(api, "messages", cursor)

The cursor is JSON: {"<channel>": "<last ts>"}; each read takes the newest of up to
CHANNELS conversations. Slack answers 200 with ok=false on errors: said as they are.
"""

import datetime as dt
import json

from src.connectors.http import Api, ConnectorError, Doc, Page, Reconnect

BASE = "https://slack.com/api/"
CHANNELS = 40
PER_CHANNEL = 100
FIRST_DAYS = 14


class SlackApi(Api):
    async def call(self, method: str, **params) -> dict:
        body = await self.get(BASE + method, **params)
        if not body.get("ok"):
            error = body.get("error", "?")
            if error in ("invalid_auth", "token_revoked", "account_inactive", "not_authed"):
                raise Reconnect("o Slack já não aceita o token: liga de novo")
            raise ConnectorError(f"o Slack respondeu: {error}")
        return body


def api(secret: dict, options: dict | None = None) -> SlackApi:
    return SlackApi(secret.get("token", ""))


async def check(secret: dict, options: dict) -> None:
    if not secret.get("token", "").startswith("xoxp-"):
        raise ConnectorError("é preciso um token de utilizador (xoxp-…): o de um bot não vê as DMs")
    who = await api(secret).call("auth.test")
    options["user"] = f"{who.get('user', '')} · {who.get('team', '')}"


def _at(ts: str) -> dt.datetime:
    return dt.datetime.fromtimestamp(float(ts), dt.UTC)


async def fetch(api: SlackApi, source: str, cursor: str | None) -> Page:
    marks: dict[str, str] = json.loads(cursor) if cursor else {}
    people = {
        u["id"]: u.get("real_name") or u.get("name", "")
        for u in (await api.call("users.list", limit=500)).get("members", [])
    }
    found = await api.call(
        "conversations.list", types="public_channel,private_channel,mpim,im",
        exclude_archived="true", limit=200,
    )  # fmt: skip
    first = str((dt.datetime.now(dt.UTC) - dt.timedelta(days=FIRST_DAYS)).timestamp())
    docs = []
    for channel in found.get("channels", [])[:CHANNELS]:
        if not (channel.get("is_member") or channel.get("is_im") or channel.get("is_mpim")):
            continue
        cid = channel["id"]
        name = (
            f"DM {people.get(channel.get('user', ''), '')}"
            if channel.get("is_im")
            else (f"#{channel.get('name', cid)}")
        )
        history = await api.call(
            "conversations.history", channel=cid, oldest=marks.get(cid, first), limit=PER_CHANNEL
        )
        for msg in history.get("messages", []):
            if msg.get("subtype") or not msg.get("text"):
                continue  # joins, bots, edits
            docs.append(
                Doc(
                    ref=f"{cid}:{msg['ts']}",
                    kind="message",
                    title=name,
                    body=msg["text"][:8000],
                    who=people.get(msg.get("user", ""), ""),
                    at=_at(msg["ts"]),
                    meta={"channel": cid, "thread": msg.get("thread_ts", "")},
                )
            )
            marks[cid] = max(marks.get(cid, "0"), msg["ts"])
    return Page(docs, json.dumps(marks))
