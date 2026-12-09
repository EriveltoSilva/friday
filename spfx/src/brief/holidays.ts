/**
 * Public holidays (brief/holidays.py): Angola's worked out here (the fixed days, and Carnival
 * and Good Friday from Easter), other countries from Nager.Date (no key; only the country and
 * the year leave the browser).
 *
 *   ofYear(fetch, year, country)   [{date: "AAAA-MM-DD", name}]
 *   on(fetch, day, country)        the holiday's name, or ""
 */

import { AppError } from "../core/errors";

const NAGER = "https://date.nager.at/api/v3/PublicHolidays";

// Angola (Lei n.º 11/18, with the 2024 changes): the fixed days, "M-D"
const ANGOLA: Record<string, string> = {
  "1-1": "Dia do Ano Novo",
  "2-4": "Dia do Início da Luta Armada de Libertação Nacional",
  "3-8": "Dia Internacional da Mulher",
  "3-23": "Dia da Libertação da África Austral",
  "4-4": "Dia da Paz e da Reconciliação Nacional",
  "5-1": "Dia Internacional do Trabalhador",
  "9-17": "Dia do Fundador da Nação e do Herói Nacional",
  "11-2": "Dia dos Finados",
  "11-11": "Dia da Independência Nacional",
  "12-25": "Dia de Natal e da Família",
};

export interface Holiday {
  date: string;
  name: string;
}

const cache = new Map<string, Holiday[]>();

/** A local date as AAAA-MM-DD. */
export function isoDay(d: Date): string {
  const pad = (n: number): string => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
}

/** Easter Sunday (the Gregorian computus, Meeus/Jones/Butcher). */
export function easter(year: number): Date {
  const a = year % 19;
  const b = Math.floor(year / 100);
  const c = year % 100;
  const d = Math.floor(b / 4);
  const e = b % 4;
  const f = Math.floor((b + 8) / 25);
  const g = Math.floor((b - f + 1) / 3);
  const h = (19 * a + b - d - g + 15) % 30;
  const i = Math.floor(c / 4);
  const k = c % 4;
  const m = (32 + 2 * e + 2 * i - h - k) % 7;
  const n = Math.floor((a + 11 * h + 22 * m) / 451);
  const month = Math.floor((h + m - 7 * n + 114) / 31);
  const day = ((h + m - 7 * n + 114) % 31) + 1;
  return new Date(year, month - 1, day);
}

export function angola(year: number): Holiday[] {
  const sunday = easter(year);
  const before = (days: number): string => isoDay(new Date(year, sunday.getMonth(), sunday.getDate() - days));
  const days = Object.entries(ANGOLA).map(([md, name]) => {
    const [m, d] = md.split("-").map(Number);
    return { date: isoDay(new Date(year, m - 1, d)), name };
  });
  days.push({ date: before(47), name: "Carnaval" }, { date: before(2), name: "Sexta-Feira Santa" });
  return days.sort((x, y) => x.date.localeCompare(y.date));
}

export async function ofYear(fetchFn: typeof fetch, year: number, country = "AO"): Promise<Holiday[]> {
  const code = (country || "AO").toUpperCase().slice(0, 2);
  if (code === "AO") return angola(year);
  const key = `${year}/${code}`;
  if (!cache.has(key)) {
    let res: Response;
    try {
      res = await fetchFn(`${NAGER}/${year}/${code}`);
    } catch {
      throw new AppError(502, "o serviço de feriados não respondeu");
    }
    if (res.status !== 200) throw new AppError(400, `não conheço os feriados de ${code}`);
    const rows = (await res.json()) as { date: string; localName?: string; name?: string; global?: boolean }[];
    cache.set(
      key,
      rows.filter((h) => h.global !== false).map((h) => ({ date: h.date, name: h.localName || h.name || "" })),
    );
  }
  return cache.get(key)!;
}

export async function on(fetchFn: typeof fetch, day: Date, country = "AO"): Promise<string> {
  try {
    const date = isoDay(day);
    return (await ofYear(fetchFn, day.getFullYear(), country)).find((h) => h.date === date)?.name ?? "";
  } catch {
    return "";
  }
}
