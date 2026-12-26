import type { Outage, Outages } from "./api.ts";

export type OutageKind = "planned" | "unplanned";
export type OutageRow = Outage & { kind: OutageKind };
export type OutageOrder = "subscribers" | "load" | "start";

/** Cuts of this size are worth a notification. */
export const LARGE_CUT = 1000;

export function outageRows(outages: Outages): OutageRow[] {
  const rows = (kind: OutageKind) => (outages[kind]?.items ?? []).map((item) => ({ ...item, kind }));
  return [...rows("planned"), ...rows("unplanned")];
}

/** Companies often send only a dash, or put one in front of the text. */
export const reasonOf = (row: Outage): string => (row.reason ?? "").replace(/^[\s-]+|[\s-]+$/g, "");

export const isOngoing = (row: Outage, now: number): boolean =>
  Date.parse(row.startTime) <= now && now < Date.parse(row.endTime);

const ORDER: Record<OutageOrder, (a: Outage, b: Outage) => number> = {
  subscribers: (a, b) => (b.effectedSubscribers ?? 0) - (a.effectedSubscribers ?? 0),
  load: (a, b) => (b.hourlyLoadAvg ?? 0) - (a.hourlyLoadAvg ?? 0),
  start: (a, b) => a.startTime.localeCompare(b.startTime),
};

export function selectOutages(
  rows: OutageRow[],
  filter: { kind: OutageKind | "all"; province: string; order: OutageOrder },
): OutageRow[] {
  return rows
    .filter((r) => (filter.kind === "all" || r.kind === filter.kind) && (!filter.province || r.province === filter.province))
    .sort(ORDER[filter.order]);
}

/** A cut keeps its identity across days, so one reported before midnight is not reported again. */
export const cutKey = (row: OutageRow): string => `${row.kind}-${row.id}`;

/** Large cuts that were not seen yet. The caller adds their keys to the seen set. */
export function newLargeCuts(rows: OutageRow[], seen: ReadonlySet<string>): OutageRow[] {
  const fresh: OutageRow[] = [];
  const taken = new Set(seen);
  for (const row of rows) {
    if ((row.effectedSubscribers ?? 0) < LARGE_CUT || taken.has(cutKey(row))) continue;
    taken.add(cutKey(row));
    fresh.push(row);
  }
  return fresh;
}
