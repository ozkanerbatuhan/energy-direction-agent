const istanbul = new Intl.DateTimeFormat("sv-SE", {
  timeZone: "Europe/Istanbul",
  year: "numeric",
  month: "2-digit",
  day: "2-digit",
  hour: "2-digit",
  hour12: false,
});

/** Hour key in Istanbul time, in the form the API uses: "2026-12-23T07". */
export function hourKey(ms: number): string {
  const part = Object.fromEntries(istanbul.formatToParts(ms).map((p) => [p.type, p.value]));
  return `${part.year}-${part.month}-${part.day}T${part.hour}`;
}

/** Current time, rounded down to the minute. */
export const currentMinute = (): number => Math.floor(Date.now() / 60_000) * 60_000;

export const dateOf = (ms: number): string => hourKey(ms).slice(0, 10);

/** "2026-12-23" moved by a number of days. */
export function shiftDate(date: string, days: number): string {
  const d = new Date(`${date}T00:00:00Z`);
  d.setUTCDate(d.getUTCDate() + days);
  return d.toISOString().slice(0, 10);
}

/** A date the page can show: a real calendar day, not after today. */
export function validDate(value: unknown, today: string): string | null {
  if (typeof value !== "string" || !/^\d{4}-\d{2}-\d{2}$/.test(value)) return null;
  const d = new Date(`${value}T00:00:00Z`);
  if (Number.isNaN(d.getTime()) || d.toISOString().slice(0, 10) !== value) return null;
  return value <= today ? value : null;
}

export const hourLabel = (hour: number): string => `${String(hour).padStart(2, "0")}:00`;

/** "07:00-08:00" */
export const hourRange = (hour: number): string => `${hourLabel(hour)}-${hourLabel((hour + 1) % 24)}`;
