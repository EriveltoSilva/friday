"""GET    /me/brief?refresh=        today's brief (made now if there is none, or refresh)
GET    /me/brief/evening?refresh=  the end of the day (done, for tomorrow, first thing)
GET    /me/brief/history          the days before
GET    /me/brief/days/{day}       one day's
GET    /me/brief/items/{item_id}  one point in full, from its origin
GET    /me/activity               everything running, or that ran, for the user
DELETE /me/reminders/{id}         cancel a reminder
"""

import datetime as dt
import uuid
from typing import Annotated

from fastapi import APIRouter, Depends

from src.brief.schemas import ActivityResponse, BriefResponse, BriefSummary, ReminderResponse
from src.brief.services import BriefService, get_brief_service
from src.core.security import CurrentUser

router = APIRouter(prefix="/me", tags=["brief"])
Service = Annotated[BriefService, Depends(get_brief_service)]


@router.get("/brief")
async def today(user: CurrentUser, service: Service, refresh: bool = False) -> BriefResponse:
    return await service.today(user, refresh)


@router.get("/brief/evening")
async def evening(user: CurrentUser, service: Service, refresh: bool = False) -> BriefResponse:
    return await service.today(user, refresh, kind="evening")


@router.get("/brief/history")
async def history(user: CurrentUser, service: Service) -> list[BriefSummary]:
    return await service.history(user)


@router.get("/brief/days/{day}")
async def of_day(day: dt.date, user: CurrentUser, service: Service) -> BriefResponse:
    return await service.of_day(user, day)


@router.get("/brief/items/{item_id}")
async def item(item_id: str, user: CurrentUser, service: Service) -> dict:
    return await service.item(user, item_id)


@router.get("/activity")
async def my_activity(user: CurrentUser, service: Service) -> ActivityResponse:
    return await service.activity(user)


@router.delete("/reminders/{reminder_id}")
async def cancel_reminder(
    reminder_id: uuid.UUID, user: CurrentUser, service: Service
) -> ReminderResponse:
    return await service.cancel_reminder(user.id, reminder_id)
