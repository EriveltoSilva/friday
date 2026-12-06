"""The weather (Open-Meteo, faked) and how the brief is put in words: only the facts."""

import datetime as dt

import httpx
import pytest

from src.agents import runtime
from src.brief import compose
from src.brief import weather as weather_api
from src.brief.schemas import BriefItem, BriefSection

REAL_CLIENT = httpx.AsyncClient  # before any test patches it
GEO = {"results": [{"name": "Luanda", "country": "Angola", "latitude": -8.8, "longitude": 13.2}]}
FORECAST = {
    "current": {
        "temperature_2m": 27.4,
        "apparent_temperature": 30.1,
        "weather_code": 2,
        "wind_speed_10m": 12,
    },
    "daily": {
        "time": ["2026-12-06", "2026-12-07"],
        "weather_code": [63, 95],
        "temperature_2m_max": [36.2, 30],
        "temperature_2m_min": [24.1, 23],
        "precipitation_probability_max": [80, 40],
        "uv_index_max": [9.1, 5],
        "wind_speed_10m_max": [20, 55],
    },
}


def fake_open_meteo(monkeypatch, geo=GEO, forecast=FORECAST, status=200) -> list[str]:
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(str(request.url))
        if status != 200:
            return httpx.Response(status)
        return httpx.Response(200, json=geo if "geocoding" in request.url.host else forecast)

    monkeypatch.setattr(
        weather_api.httpx,
        "AsyncClient",
        lambda **kw: REAL_CLIENT(transport=httpx.MockTransport(handler), **kw),
    )
    return seen


async def test_the_forecast_and_its_warnings(monkeypatch):
    seen = fake_open_meteo(monkeypatch)
    w = await weather_api.forecast("  Luanda ", 9)  # at most 7 days
    assert w["place"] == "Luanda, Angola"
    assert w["now"] == {
        "temperature": 27,
        "feels_like": 30,
        "sky": "parcialmente nublado",
        "wind": 12,
    }
    today, tomorrow = w["days"]
    assert today["sky"] == "chuva"
    assert today["warnings"] == ["chuva provável (80%)", "calor (36 °C)", "UV muito alto (9)"]
    assert tomorrow["warnings"] == ["vento forte (55 km/h)", "trovoada"]
    assert "name=Luanda" in seen[0] and "forecast_days=7" in seen[1]


async def test_a_slow_source_says_so(settings, monkeypatch):
    import asyncio

    from src.brief import sources

    async def slow():
        await asyncio.sleep(1)

    monkeypatch.setattr(sources, "TIMEOUT", 0.01)
    assert await sources._timed(slow(), "o tempo") == (None, "não consegui ler o tempo a tempo")


async def test_weather_failures(monkeypatch):
    with pytest.raises(weather_api.WeatherError, match="diz a cidade"):
        await weather_api.forecast("", 1)
    fake_open_meteo(monkeypatch, geo={"results": []})
    with pytest.raises(weather_api.WeatherError, match="não encontrei a cidade «Atlântida»"):
        await weather_api.forecast("Atlântida", 1)
    fake_open_meteo(monkeypatch, status=503)
    with pytest.raises(weather_api.WeatherError, match="não respondeu"):
        await weather_api.forecast("Luanda", 1)
    fake_open_meteo(monkeypatch, forecast={"current": {}, "daily": {"time": ["2026-12-06"]}})
    w = await weather_api.forecast("Luanda", 1)
    assert w["days"][0]["sky"] == "" and w["days"][0]["warnings"] == []


SECTIONS = [
    BriefSection(
        key="attention",
        title="À tua espera",
        items=[
            BriefItem(
                id="agent:1",
                title="O agente «Relatório» falhou",
                when="07:40",
                detail="sem acesso à pasta",
                important=True,
            ),
        ],
    ),
    BriefSection(
        key="baio",
        title="O que o BAIO fez",
        items=[BriefItem(id=f"agent:{i}", title=f"«Tarefa {i}» terminou") for i in range(5)],
    ),
    BriefSection(key="news", title="Notícias", error="não consegui ler as notícias a tempo"),
]
NOW = dt.datetime(2026, 12, 6, 8, 5)


def test_facts_carry_their_origin():
    text = compose.facts(SECTIONS)
    assert "[agent:1] (importante) O agente «Relatório» falhou — 07:40 — sem acesso à pasta" in text
    assert "(não consegui ler: não consegui ler as notícias a tempo)" in text


def test_numbers_must_come_from_the_facts():
    known = compose.facts(SECTIONS)
    assert compose.unsupported("Falhou às 07:40, e às 7h40 também; 3 agentes.", known) == []
    assert compose.unsupported("Tens reunião às 10:30 e 250 emails.", known) == ["10:30", "250"]


def test_the_plain_brief():
    text, spoken = compose.plain(SECTIONS, "Erivelto", NOW)
    assert text.startswith("Bom dia, Erivelto.")
    assert "### À tua espera" in text and "- **O agente «Relatório» falhou** — 07:40" in text
    assert "_Notícias: não consegui ler as notícias a tempo._" in text
    assert (
        "O que o BAIO fez: «Tarefa 0» terminou; «Tarefa 1» terminou; «Tarefa 2» terminou, e mais 2."
        in spoken
    )
    assert "às 07:40" in spoken and "#" not in spoken and spoken.endswith("algum ponto?")
    empty, said = compose.plain([], "Ana", NOW.replace(hour=21))
    assert empty == said == "Boa noite, Ana. Hoje não há nada à tua espera."


def test_spoken_is_cut_at_a_sentence():
    text = "Uma frase curta. " * 100
    cut = compose.trim_spoken(text, 20)
    assert cut.endswith(".") and len(cut.split()) <= 20
    assert compose.trim_spoken("palavra " * 50, 10).split() == ["palavra"] * 10


def _answer(written: str, spoken: str) -> str:
    return f"{compose.WRITTEN}\n{written}\n{compose.SPOKEN}\n{spoken}"


async def test_the_model_writes_it(settings, monkeypatch):
    asked: list[str] = []

    async def complete(settings, prompt):
        asked.append(prompt)
        return _answer(
            "Bom dia, Erivelto.\n### À tua espera\n- falhou às 07:40",
            "Bom dia. Falhou às sete e quarenta.",
        )

    monkeypatch.setattr(runtime, "complete", complete)
    text, spoken, model = await compose.write(settings, SECTIONS, "Erivelto", NOW)
    assert "falhou às 07:40" in text and spoken == "Bom dia. Falhou às sete e quarenta."
    assert model  # the model that wrote it
    assert '"Erivelto" uma vez' in asked[0] and "[agent:1]" in asked[0]


async def test_invented_numbers_are_written_again_then_left_out(settings, monkeypatch):
    answers = [
        _answer("Reunião às 10:30.", "Reunião às 10:30."),  # not in the facts
        _answer("Falhou às 07:40.", "Falhou às 07:40."),
    ]
    prompts: list[str] = []

    async def complete(settings, prompt):
        prompts.append(prompt)
        return answers.pop(0)

    monkeypatch.setattr(runtime, "complete", complete)
    text, _, _ = await compose.write(settings, SECTIONS, "Ana", NOW)
    assert text == "Falhou às 07:40."
    assert "não estão nos factos: 10:30" in prompts[1]

    async def always_wrong(settings, prompt):
        return _answer("Tens 250 emails.", "Tens 250 emails.")

    monkeypatch.setattr(runtime, "complete", always_wrong)
    text, _, model = await compose.write(settings, SECTIONS, "Ana", NOW)
    assert text.startswith("Bom dia, Ana.") and model == ""  # put together without a model


async def test_a_model_that_fails_or_rambles(settings, monkeypatch):
    async def broken(settings, prompt):
        raise RuntimeError("quota")

    monkeypatch.setattr(runtime, "complete", broken)
    text, _, model = await compose.write(settings, SECTIONS, "Ana", NOW)
    assert text.startswith("Bom dia, Ana.") and model == ""

    async def no_marks(settings, prompt):
        return "Aqui está o teu dia!"

    monkeypatch.setattr(runtime, "complete", no_marks)
    assert (await compose.write(settings, SECTIONS, "Ana", NOW))[2] == ""
    # nothing to tell: no model at all
    assert (await compose.write(settings, [], "Ana", NOW))[0].endswith("nada à tua espera.")
