/**
 * The weather, from Open-Meteo (brief/weather.py): no key, the place found by name, the
 * forecast in the place's own time. Only the city's name leaves the browser (never who asked).
 *
 *   forecast(fetch, city, days)   {place, now, days: [...]}   (AppError 400 when it can't)
 */

import { AppError } from "../core/errors";

const GEOCODE = "https://geocoding-api.open-meteo.com/v1/search";
const FORECAST = "https://api.open-meteo.com/v1/forecast";
const MAX_DAYS = 7;

// WMO weather codes, as Open-Meteo gives them
const CODES: Record<number, string> = {
  0: "céu limpo", 1: "quase limpo", 2: "parcialmente nublado", 3: "nublado",
  45: "nevoeiro", 48: "nevoeiro com geada", 51: "chuvisco fraco", 53: "chuvisco",
  55: "chuvisco forte", 56: "chuvisco gelado", 57: "chuvisco gelado forte",
  61: "chuva fraca", 63: "chuva", 65: "chuva forte", 66: "chuva gelada",
  67: "chuva gelada forte", 71: "neve fraca", 73: "neve", 75: "neve forte",
  77: "grãos de neve", 80: "aguaceiros fracos", 81: "aguaceiros", 82: "aguaceiros fortes",
  85: "aguaceiros de neve", 86: "aguaceiros de neve fortes", 95: "trovoada",
  96: "trovoada com granizo", 99: "trovoada com granizo forte",
}; // prettier-ignore
const RAIN_LIKELY = 60; // % chance of rain worth a warning
const HOT = 35; // °C
const UV_HIGH = 8;
const WINDY = 50; // km/h

export interface WeatherDay {
  date: string;
  sky: string;
  code: number | null;
  min: number | null;
  max: number | null;
  rain_chance: number | null;
  uv: number | null;
  wind: number | null;
  warnings: string[];
}

export interface Forecast {
  place: string;
  now: { temperature: number | null; feels_like: number | null; sky: string; wind: number | null };
  days: WeatherDay[];
  source: string;
}

const whole = (x: unknown): number | null => (typeof x === "number" ? Math.round(x) : null);
const sky = (code: unknown): string => (typeof code === "number" ? (CODES[code] ?? "tempo variável") : "");

export function warnings(day: Omit<WeatherDay, "warnings">): string[] {
  const out: string[] = [];
  if ((day.rain_chance ?? 0) >= RAIN_LIKELY) out.push(`chuva provável (${day.rain_chance}%)`);
  if ((day.max ?? 0) >= HOT) out.push(`calor (${day.max} °C)`);
  if ((day.uv ?? 0) >= UV_HIGH) out.push(`UV muito alto (${Math.round(day.uv ?? 0)})`);
  if ((day.wind ?? 0) >= WINDY) out.push(`vento forte (${day.wind} km/h)`);
  if ((day.code ?? 0) >= 95) out.push("trovoada");
  return out;
}

async function getJson<T>(fetchFn: typeof fetch, url: string): Promise<T> {
  try {
    const res = await fetchFn(url);
    if (!res.ok) throw new Error(String(res.status));
    return (await res.json()) as T;
  } catch {
    throw new AppError(502, "o serviço do tempo não respondeu");
  }
}

export async function forecast(fetchFn: typeof fetch, city: string, days = 1): Promise<Forecast> {
  const name = String(city ?? "").split(/\s+/).join(" ").trim().slice(0, 80);
  if (!name) throw new AppError(400, "diz a cidade (ou escolhe-a em Hoje → Preferências)");
  const n = Math.max(1, Math.min(Math.round(Number(days) || 1), MAX_DAYS));
  const found = await getJson<{ results?: { name?: string; country?: string; latitude: number; longitude: number }[] }>(
    fetchFn,
    `${GEOCODE}?name=${encodeURIComponent(name)}&count=1&language=pt&format=json`,
  );
  const place = found.results?.[0];
  if (!place) throw new AppError(400, `não encontrei a cidade «${name}»`);
  const params = new URLSearchParams({
    latitude: String(place.latitude),
    longitude: String(place.longitude),
    timezone: "auto",
    forecast_days: String(n),
    current: "temperature_2m,apparent_temperature,weather_code,wind_speed_10m",
    daily: "weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max,uv_index_max,wind_speed_10m_max",
  });
  // eslint-disable-next-line @typescript-eslint/no-explicit-any -- Open-Meteo's JSON, read by column
  const data = await getJson<{ current?: any; daily?: any }>(fetchFn, `${FORECAST}?${params}`);
  const current = data.current ?? {};
  const daily = data.daily ?? {};
  const col = (key: string, i: number): number | null => (daily[key] ?? [])[i] ?? null;
  const out: WeatherDay[] = (daily.time ?? []).map((date: string, i: number) => {
    const day = {
      date,
      sky: sky(col("weather_code", i)),
      code: col("weather_code", i),
      min: whole(col("temperature_2m_min", i)),
      max: whole(col("temperature_2m_max", i)),
      rain_chance: col("precipitation_probability_max", i),
      uv: col("uv_index_max", i),
      wind: whole(col("wind_speed_10m_max", i)),
    };
    return { ...day, warnings: warnings(day) };
  });
  return {
    place: [place.name, place.country].filter(Boolean).join(", "),
    now: {
      temperature: whole(current.temperature_2m),
      feels_like: whole(current.apparent_temperature),
      sky: sky(current.weather_code),
      wind: whole(current.wind_speed_10m),
    },
    days: out,
    source: "Open-Meteo",
  };
}
