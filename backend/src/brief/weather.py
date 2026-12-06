"""The weather, from Open-Meteo: no key, the place found by name, the forecast in the
place's own time. Only the city's name leaves the server (never who asked).

    forecast(city, days)   {place, now, days: [...], warnings: [...]}   (WeatherError)
"""

import httpx

GEOCODE = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST = "https://api.open-meteo.com/v1/forecast"
TIMEOUT = 8.0
MAX_DAYS = 7

# WMO weather codes, as Open-Meteo gives them
CODES = {
    0: "céu limpo", 1: "quase limpo", 2: "parcialmente nublado", 3: "nublado",
    45: "nevoeiro", 48: "nevoeiro com geada", 51: "chuvisco fraco", 53: "chuvisco",
    55: "chuvisco forte", 56: "chuvisco gelado", 57: "chuvisco gelado forte",
    61: "chuva fraca", 63: "chuva", 65: "chuva forte", 66: "chuva gelada",
    67: "chuva gelada forte", 71: "neve fraca", 73: "neve", 75: "neve forte",
    77: "grãos de neve", 80: "aguaceiros fracos", 81: "aguaceiros", 82: "aguaceiros fortes",
    85: "aguaceiros de neve", 86: "aguaceiros de neve fortes", 95: "trovoada",
    96: "trovoada com granizo", 99: "trovoada com granizo forte",
}  # fmt: skip
RAIN_LIKELY = 60  # % chance of rain that is worth a warning
HOT = 35  # °C
UV_HIGH = 8
WINDY = 50  # km/h


class WeatherError(Exception):
    """Said to the user: the place was not found, or the service did not answer."""


def _whole(x):
    """Temperatures and wind said as whole numbers (29.7 → 30)."""
    return round(x) if isinstance(x, (int, float)) else x


def _say(code) -> str:
    return CODES.get(int(code), "tempo variável") if code is not None else ""


def warnings(day: dict) -> list[str]:
    out = []
    if (day.get("rain_chance") or 0) >= RAIN_LIKELY:
        out.append(f"chuva provável ({day['rain_chance']}%)")
    if (day.get("max") or 0) >= HOT:
        out.append(f"calor ({day['max']} °C)")
    if (day.get("uv") or 0) >= UV_HIGH:
        out.append(f"UV muito alto ({round(day['uv'])})")
    if (day.get("wind") or 0) >= WINDY:
        out.append(f"vento forte ({day['wind']} km/h)")
    if int(day.get("code") or 0) >= 95:
        out.append("trovoada")
    return out


async def _get(client: httpx.AsyncClient, url: str, params: dict) -> dict:
    try:
        r = await client.get(url, params=params)
        r.raise_for_status()
        return r.json()
    except (httpx.HTTPError, ValueError) as e:
        raise WeatherError("o serviço do tempo não respondeu") from e


async def forecast(city: str, days: int = 1) -> dict:
    city = " ".join(str(city or "").split())[:80]
    if not city:
        raise WeatherError("diz a cidade (ou escolhe-a nas Definições → O meu dia)")
    days = max(1, min(int(days or 1), MAX_DAYS))
    async with httpx.AsyncClient(timeout=TIMEOUT) as client:
        found = await _get(
            client, GEOCODE, {"name": city, "count": 1, "language": "pt", "format": "json"}
        )
        if not found.get("results"):
            raise WeatherError(f"não encontrei a cidade «{city}»")
        place = found["results"][0]
        data = await _get(
            client,
            FORECAST,
            {
                "latitude": place["latitude"],
                "longitude": place["longitude"],
                "timezone": "auto",
                "forecast_days": days,
                "current": "temperature_2m,apparent_temperature,weather_code,wind_speed_10m",
                "daily": "weather_code,temperature_2m_max,temperature_2m_min,"
                "precipitation_probability_max,uv_index_max,wind_speed_10m_max",
            },
        )
    current, daily = data.get("current") or {}, data.get("daily") or {}

    def col(name: str, i: int):
        values = daily.get(name) or []
        return values[i] if i < len(values) else None

    out_days = []
    for i, date in enumerate(daily.get("time") or []):
        day = {
            "date": date,
            "sky": _say(col("weather_code", i)),
            "code": col("weather_code", i),
            "min": _whole(col("temperature_2m_min", i)),
            "max": _whole(col("temperature_2m_max", i)),
            "rain_chance": col("precipitation_probability_max", i),
            "uv": col("uv_index_max", i),
            "wind": _whole(col("wind_speed_10m_max", i)),
        }
        day["warnings"] = warnings(day)
        out_days.append(day)
    return {
        "place": ", ".join(p for p in (place.get("name"), place.get("country")) if p),
        "now": {
            "temperature": _whole(current.get("temperature_2m")),
            "feels_like": _whole(current.get("apparent_temperature")),
            "sky": _say(current.get("weather_code")),
            "wind": _whole(current.get("wind_speed_10m")),
        },
        "days": out_days,
        "source": "Open-Meteo",
    }
