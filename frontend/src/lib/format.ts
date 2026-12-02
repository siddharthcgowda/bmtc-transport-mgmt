/** Display helpers. Kept pure so they are easy to unit-test. */

export const DIRECTION_LABEL: Record<string, string> = {
  FROM_TTMC: "From Banashankari TTMC",
  TO_TTMC: "To Banashankari TTMC",
};

export function directionLabel(d: string): string {
  return DIRECTION_LABEL[d] ?? d;
}

export function fmtInt(n: number | null | undefined): string {
  if (n === null || n === undefined || Number.isNaN(Number(n))) return "—";
  return Math.round(Number(n)).toLocaleString("en-IN");
}

export function fmtNum(n: number | null | undefined, digits = 1): string {
  if (n === null || n === undefined || Number.isNaN(Number(n))) return "—";
  return Number(n).toLocaleString("en-IN", { minimumFractionDigits: digits, maximumFractionDigits: digits });
}

export function fmtPct(share: number | null | undefined, digits = 1): string {
  if (share === null || share === undefined || Number.isNaN(Number(share))) return "—";
  return `${(Number(share) * 100).toFixed(digits)} %`;
}

export function fmtInr(n: number | null | undefined): string {
  if (n === null || n === undefined || Number.isNaN(Number(n))) return "—";
  const v = Number(n);
  return `₹${Number.isInteger(v) ? v : v.toFixed(2)}`;
}

/** "2026-12-01T10:15:00+05:30" → "1 Dec 2026, 10:15" (date-only strings stay date-only). */
export function fmtDateTime(s: string | null | undefined): string {
  if (!s) return "—";
  if (/^\d{4}-\d{2}-\d{2}$/.test(s)) return fmtDate(s);
  const d = new Date(s);
  if (Number.isNaN(d.getTime())) return s;
  return d.toLocaleString("en-IN", { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit", hour12: false });
}

export function fmtDate(s: string | null | undefined): string {
  if (!s) return "—";
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(s);
  if (!m) return s;
  const d = new Date(Date.UTC(Number(m[1]), Number(m[2]) - 1, Number(m[3])));
  return d.toLocaleDateString("en-IN", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });
}

const SPECIAL: Record<string, string> = { AM_PEAK: "AM peak", PM_PEAK: "PM peak", VAYU_VAJRA: "Vayu Vajra", TTMC: "TTMC" };

export function humanize(code: string | null | undefined): string {
  if (!code) return "—";
  if (SPECIAL[code]) return SPECIAL[code];
  return code
    .toLowerCase()
    .split("_")
    .map((w, i) => (i === 0 ? w.charAt(0).toUpperCase() + w.slice(1) : w))
    .join(" ");
}

/** Add days to a YYYY-MM-DD string (UTC arithmetic, no time-zone drift). */
export function addDays(iso: string, days: number): string {
  const [y, m, d] = iso.split("-").map(Number);
  const t = new Date(Date.UTC(y, m - 1, d + days));
  return t.toISOString().slice(0, 10);
}

export function isIsoDate(s: string): boolean {
  return /^\d{4}-\d{2}-\d{2}$/.test(s) && !Number.isNaN(Date.parse(s));
}
