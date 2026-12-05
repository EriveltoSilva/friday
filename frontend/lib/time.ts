/** "há 4 horas", "ontem", "17 nov.", "3 ago. 2025": how long ago, as the lists show it. */

const relative = new Intl.RelativeTimeFormat("pt-PT", { numeric: "auto" });

export function ago(iso: string, now = Date.now()): string {
  const then = new Date(iso);
  const seconds = Math.round((now - then.getTime()) / 1000);
  if (seconds < 60) return "agora mesmo";
  if (seconds < 3600) return relative.format(-Math.floor(seconds / 60), "minute");
  if (seconds < 86400) return relative.format(-Math.floor(seconds / 3600), "hour");
  if (seconds < 2 * 86400) return relative.format(-1, "day"); // "ontem"
  const sameYear = then.getFullYear() === new Date(now).getFullYear();
  return then.toLocaleDateString("pt-PT", { day: "numeric", month: "short", ...(sameYear ? {} : { year: "numeric" }) });
}
