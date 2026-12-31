import { tr } from "./i18n";

/** Days are kept as "2026-12-31" and shown and typed as 31/12/2026, whatever language the computer is set to. */

const ISO = /^(\d{4})-(\d{2})-(\d{2})$/;
const pad = (n: number) => String(n).padStart(2, "0");

function realDay(y: number, m: number, d: number): string | null {
  const day = new Date(Date.UTC(y, m - 1, d));
  const exists = day.getUTCFullYear() === y && day.getUTCMonth() === m - 1 && day.getUTCDate() === d;
  return exists && y >= 2000 && y <= 2100 ? `${y}-${pad(m)}-${pad(d)}` : null;
}

/** "31/12/2026", "31-12-26", "31122026" or "31/12" (this year) as "2026-12-31". Null when it is not a day. */
export function parseDay(text: string): string | null {
  const t = text.trim();
  const iso = ISO.exec(t);
  if (iso) return realDay(Number(iso[1]), Number(iso[2]), Number(iso[3]));
  const m = /^(\d{1,2})[\s./-]+(\d{1,2})(?:[\s./-]+(\d{4}|\d{2}))?$/.exec(t) ?? /^(\d{2})(\d{2})(\d{4}|\d{2})$/.exec(t);
  if (!m) return null;
  const year = !m[3] ? new Date().getFullYear() : Number(m[3].length === 2 ? `20${m[3]}` : m[3]);
  return realDay(year, Number(m[2]), Number(m[1]));
}

export const isDay = (value: string) => ISO.test(value) && parseDay(value) === value;

export const dayText = (value: string) => {
  const m = ISO.exec(value);
  return m ? `${m[3]}/${m[2]}/${m[1]}` : value;
};

/** What to say when one of these boxes holds something that is not a day; "" when all are fine (empty is fine too). */
export function wrongDay(boxes: Record<string, string | null>): string {
  const wrong = Object.entries(boxes).find(([, value]) => value && !isDay(value));
  return wrong ? tr('{box}: "{typed}" can\'t be used. Type the day like 31/12/2026 (years 2000 to 2100).', { box: wrong[0], typed: wrong[1]! }) : "";
}
