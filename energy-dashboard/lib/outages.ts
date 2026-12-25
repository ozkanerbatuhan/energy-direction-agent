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

export interface OutageFilters {
  kind: OutageKind | "all";
  province: string;
  order: OutageOrder;
}

export const DEFAULT_OUTAGE_FILTERS: OutageFilters = {
  kind: "all",
  province: "",
  order: "subscribers",
};

/** Read the power-cut filters from the address; unknown values fall back to the defaults. */
export function readOutageFilters(params: Pick<URLSearchParams, "get">): OutageFilters {
  const kind = params.get("kind");
  const order = params.get("order");
  return {
    kind: kind === "planned" || kind === "unplanned" ? kind : "all",
    province: params.get("province") ?? "",
    order: order === "load" || order === "start" ? order : "subscribers",
  };
}

/** Write the filters into the address params, leaving the defaults out. */
export function writeOutageFilters(params: URLSearchParams, filters: OutageFilters): URLSearchParams {
  if (filters.kind === "all") params.delete("kind");
  else params.set("kind", filters.kind);
  if (filters.province) params.set("province", filters.province);
  else params.delete("province");
  if (filters.order === "subscribers") params.delete("order");
  else params.set("order", filters.order);
  return params;
}
