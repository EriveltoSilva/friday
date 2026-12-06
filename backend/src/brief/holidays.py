"""Public holidays, for the brief ("amanhã é feriado") and for planning meetings: Angola's
worked out here (fixed dates, and Carnival and Good Friday from Easter), the other
countries from Nager.Date (no key; only the country and the year leave the server).

    of_year(year, country="AO")  -> [(date, name)]       (HolidayError)
    on(day, country="AO")        -> the holiday's name, or ""
"""

import datetime as dt

import httpx

NAGER = "https://date.nager.at/api/v3/PublicHolidays/{year}/{country}"
TIMEOUT = 8.0

# Angola (Lei n.º 11/18, with the 2024 changes): the fixed days
ANGOLA = {
    (1, 1): "Dia do Ano Novo",
    (2, 4): "Dia do Início da Luta Armada de Libertação Nacional",
    (3, 8): "Dia Internacional da Mulher",
    (3, 23): "Dia da Libertação da África Austral",
    (4, 4): "Dia da Paz e da Reconciliação Nacional",
    (5, 1): "Dia Internacional do Trabalhador",
    (9, 17): "Dia do Fundador da Nação e do Herói Nacional",
    (11, 2): "Dia dos Finados",
    (11, 11): "Dia da Independência Nacional",
    (12, 25): "Dia de Natal e da Família",
}
_cache: dict[tuple[int, str], list[tuple[dt.date, str]]] = {}


class HolidayError(Exception):
    """Said to the user: the country is unknown, or the service did not answer."""


def easter(year: int) -> dt.date:
    """Easter Sunday (the Gregorian computus, Meeus/Jones/Butcher)."""
    a, b, c = year % 19, year // 100, year % 100
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    m = (32 + 2 * e + 2 * i - h - k) % 7
    n = (a + 11 * h + 22 * m) // 451
    month, day = divmod(h + m - 7 * n + 114, 31)
    return dt.date(year, month, day + 1)


def angola(year: int) -> list[tuple[dt.date, str]]:
    sunday = easter(year)
    days = [(dt.date(year, m, d), name) for (m, d), name in ANGOLA.items()]
    days += [
        (sunday - dt.timedelta(days=47), "Carnaval"),
        (sunday - dt.timedelta(days=2), "Sexta-Feira Santa"),
    ]
    return sorted(days)


async def of_year(year: int, country: str = "AO") -> list[tuple[dt.date, str]]:
    country = (country or "AO").upper()[:2]
    if country == "AO":
        return angola(year)
    if (year, country) not in _cache:
        try:
            async with httpx.AsyncClient(timeout=TIMEOUT) as c:
                r = await c.get(NAGER.format(year=year, country=country))
        except httpx.HTTPError as e:
            raise HolidayError("o serviço de feriados não respondeu") from e
        if r.status_code != 200 or not r.content:
            raise HolidayError(f"não conheço os feriados de {country}")
        _cache[(year, country)] = [
            (dt.date.fromisoformat(h["date"]), h.get("localName") or h.get("name", ""))
            for h in r.json()
            if h.get("global", True)
        ]
    return _cache[(year, country)]


async def on(day: dt.date, country: str = "AO") -> str:
    try:
        return next((name for d, name in await of_year(day.year, country) if d == day), "")
    except HolidayError:
        return ""
