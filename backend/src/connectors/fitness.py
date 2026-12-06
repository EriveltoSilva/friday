"""Health and activity (sensitive: the user connects them explicitly): Oura's sleep,
readiness and activity (OpenJarvis' oura.py) and Strava's workouts (strava.py).

    oura:   api(secret) / check / fetch(api, "health", _)   the last DAYS days, read again
    strava: api(token) / fetch(api, "health", cursor)       activities after the cursor (epoch)
"""

import datetime as dt

from src.connectors.http import Api, Doc, Page, when

DAYS = 7
OURA = "https://api.ouraring.com/v2/usercollection"
STRAVA = "https://www.strava.com/api/v3"
OURA_KINDS = {"daily_sleep": "Sono", "daily_readiness": "Prontidão", "daily_activity": "Atividade"}


class Oura:
    @staticmethod
    def api(secret: dict, options: dict | None = None) -> Api:
        return Api(secret.get("token", ""), OURA)

    @staticmethod
    async def check(secret: dict, options: dict) -> None:
        info = await Api(secret.get("token", ""), OURA).get("/personal_info")
        options["email"] = info.get("email", "")

    @staticmethod
    async def fetch(api: Api, source: str, cursor: str | None) -> Page:
        end = dt.date.today()
        start = end - dt.timedelta(days=DAYS)
        docs = []
        for kind, label in OURA_KINDS.items():
            body = await api.get(f"/{kind}", start_date=start.isoformat(), end_date=end.isoformat())
            for day in body.get("data", []):
                score = day.get("score")
                extra = {k: day[k] for k in ("steps", "active_calories") if k in day}
                docs.append(
                    Doc(
                        ref=f"{kind}:{day.get('day')}",
                        kind="health",
                        title=f"{label} {day.get('day')}: {score}",
                        body=", ".join(
                            f"{k} {v}" for k, v in (day.get("contributors") or {}).items()
                        ),
                        at=when(f"{day.get('day')}T00:00:00"),
                        meta={"type": kind, "score": score, **extra},
                    )
                )
        return Page(docs)


class Strava:
    @staticmethod
    def api(token: str) -> Api:
        return Api(token, STRAVA)

    @staticmethod
    async def fetch(api: Api, source: str, cursor: str | None) -> Page:
        after = (
            int(cursor)
            if cursor
            else int((dt.datetime.now(dt.UTC) - dt.timedelta(days=30)).timestamp())
        )
        found = await api.request(
            "GET", "/athlete/activities", params={"after": after, "per_page": 50}
        )
        docs, top = [], after
        for a in found or []:
            at = when(a.get("start_date"))
            top = max(top, int(at.timestamp()) if at else top)
            km, minutes = (a.get("distance") or 0) / 1000, (a.get("moving_time") or 0) // 60
            docs.append(
                Doc(
                    ref=str(a["id"]),
                    kind="health",
                    title=f"{a.get('sport_type') or a.get('type')}: {a.get('name', '')}",
                    body=f"{km:.1f} km em {minutes} min",
                    at=at,
                    url=f"https://www.strava.com/activities/{a['id']}",
                    meta={"type": "workout", "km": round(km, 2), "minutes": minutes},
                )
            )
        return Page(docs, str(top), more=len(found or []) == 50)
