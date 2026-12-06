"""The day's alerts from the connected accounts: a meeting about to start, an important
email that just arrived. Each one a notification, once (kind + ref); the apps show it as a
toast and the voice says it at a calm moment, unless it falls in the user's quiet hours
(the notification is then `silent`: jobs/services.py). Off when the user turned the
alerts off (Definições → O meu dia). The agents' own news are notifications already.

    tick(now)   on every brief tick (brief/schedule.py)
"""

import datetime as dt

from sqlalchemy import String, and_, cast, exists, select

from src.connectors.models import ConnectorAccount, ConnectorItem
from src.core.database import get_sessionmaker, utcnow
from src.identity.models import UserSettings
from src.identity.schemas import SettingsResponse
from src.jobs.models import Notification

SOON = dt.timedelta(minutes=10)  # "reunião daqui a 10 minutos"
FRESH = dt.timedelta(minutes=15)  # an email this recent is news


def _told(kind: str):
    """Not told yet: no notification of this kind for this item."""
    return ~exists().where(
        and_(
            Notification.user_id == ConnectorItem.user_id,
            Notification.kind == kind,
            Notification.ref == cast(ConnectorItem.id, String),
        )
    )


async def tick(now: dt.datetime | None = None) -> int:
    now = now or utcnow()
    added = 0
    async with get_sessionmaker()() as db:
        base = (
            select(ConnectorItem)
            .join(ConnectorAccount, ConnectorAccount.id == ConnectorItem.account_id)
            .where(ConnectorAccount.enabled.is_(True))
        )
        meetings = (
            await db.scalars(
                base.where(
                    ConnectorItem.kind == "event",
                    ConnectorItem.at > now,
                    ConnectorItem.at <= now + SOON,
                    _told("meeting"),
                )
            )
        ).all()
        mails = (
            await db.scalars(
                base.where(
                    ConnectorItem.kind == "email",
                    ConnectorItem.important.is_(True),
                    ConnectorItem.done.is_(False),
                    ConnectorItem.at >= now - FRESH,
                    ConnectorItem.created_at >= now - FRESH,
                    _told("email"),
                )
            )
        ).all()
        users = {i.user_id for i in [*meetings, *mails]}
        rows = (
            await db.execute(
                select(UserSettings.user_id, UserSettings.data).where(
                    UserSettings.user_id.in_(users)
                )
            )
        ).all()
        prefs = {r.user_id: SettingsResponse.model_validate(dict(r.data)).brief for r in rows}
        for item in meetings:
            if (item.meta or {}).get("cancelled") or not prefs.get(item.user_id, _ON).alerts:
                continue
            minutes = max(1, round((item.at - now).total_seconds() / 60))
            where = (item.meta or {}).get("location") or ""
            db.add(
                Notification(
                    user_id=item.user_id,
                    kind="meeting",
                    ref=str(item.id),
                    title=f"Reunião daqui a {minutes} minutos: {item.title}"[:200],
                    body=" · ".join(b for b in (where, (item.meta or {}).get("online", "")) if b)[
                        :1000
                    ],
                )
            )
            added += 1
        for item in mails:
            if not prefs.get(item.user_id, _ON).alerts:
                continue
            db.add(
                Notification(
                    user_id=item.user_id,
                    kind="email",
                    ref=str(item.id),
                    title=f"Chegou um email importante de {item.who or 'alguém'}"[:200],
                    body=item.title[:1000],
                )
            )
            added += 1
        await db.commit()
    return added


_ON = SettingsResponse().brief  # no settings saved: the defaults (alerts on)
