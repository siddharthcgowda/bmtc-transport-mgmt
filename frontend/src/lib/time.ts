/** Timetable helpers: departures are "HH:MM:SS" strings from the API (real reference timetable). */
import type { DayType } from "../api/types";

export function toMinutes(hhmmss: string): number {
  const [h, m] = hhmmss.split(":").map(Number);
  return h * 60 + (m || 0);
}

export function shortTime(hhmmss: string): string {
  return hhmmss.slice(0, 5);
}

export function dayTypeOf(d: Date): DayType {
  const wd = d.getDay();
  return wd === 0 ? "SUNDAY" : wd === 6 ? "SATURDAY" : "WEEKDAY";
}

/** The next `n` departures at or after `now` (same day only; the timetable has no after-midnight trips). */
export function nextDepartures(departures: string[], now: Date, n = 3): string[] {
  const cur = now.getHours() * 60 + now.getMinutes();
  return departures.filter((t) => toMinutes(t) >= cur).slice(0, n);
}

/** Group departures by hour for a compact timetable grid: { "06": ["06:05", "06:35"], ... } */
export function groupByHour(departures: string[]): [string, string[]][] {
  const out = new Map<string, string[]>();
  for (const t of departures) {
    const h = t.slice(0, 2);
    if (!out.has(h)) out.set(h, []);
    out.get(h)!.push(t.slice(3, 5));
  }
  return [...out.entries()];
}
