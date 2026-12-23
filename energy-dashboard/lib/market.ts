import type { ConsumptionItem, Finance, GenerationItem, Items, LoadPlanItem, ProductionPlanItem } from "./api.ts";

/** 24 values of one day from an EPİAŞ item list, null where nothing is published. */
export function dayValues<T extends { date: string }>(
  list: Items<T> | undefined,
  date: string,
  read: (item: T) => number | null,
): (number | null)[] {
  const values: (number | null)[] = Array(24).fill(null);
  for (const item of list?.items ?? []) {
    if (item.date?.startsWith(date)) values[Number(item.date.slice(11, 13))] = read(item) ?? null;
  }
  return values;
}

export type EnergyRow = {
  hour: number;
  loadPlan: number | null;
  consumption: number | null;
  productionPlan: number | null;
  generation: number | null;
  /** EPİAŞ is still adding meters to this hour, so its values are too low */
  partial: boolean;
};

/**
 * The newest hour comes in piece by piece, so it looks like a sudden drop. In 2026 the consumption,
 * as a share of the load plan, fell by more than 5% from one hour to the next in under 1% of all hours.
 */
const NORMAL_STEP = 0.95;
/** Smallest normal share of the plan, for the first hour of a day, which has no hour before it. */
const SMALLEST_SHARE = 0.75;

export function energyRows(
  date: string,
  loadPlan: Items<LoadPlanItem>,
  consumption: Items<ConsumptionItem>,
  productionPlan: Items<ProductionPlanItem>,
  generation: Items<GenerationItem>,
): EnergyRow[] {
  const plan = dayValues(loadPlan, date, (i) => i.lep);
  const used = dayValues(consumption, date, (i) => i.consumption);
  const planned = dayValues(productionPlan, date, (i) => i.toplam);
  const made = dayValues(generation, date, (i) => i.total);
  const newest = used.findLastIndex((v) => v !== null);
  const share = (hour: number) => (used[hour] && plan[hour] ? used[hour] / plan[hour] : null);
  const before = share(newest - 1);
  const newestShare = share(newest);
  const isPartial = newestShare !== null && newestShare < (before ? before * NORMAL_STEP : SMALLEST_SHARE);
  return plan.map((load, hour) => ({
    hour,
    loadPlan: load,
    consumption: used[hour],
    productionPlan: planned[hour],
    generation: made[hour],
    partial: hour === newest && isPartial,
  }));
}

export type PriceRow = {
  hour: number;
  ptf: number | null;
  smf: number | null;
  up: number | null;
  down: number | null;
  net: number | null;
};

/** EPİAŞ sends zeros for hours it has not published yet, so the direction decides what counts. */
export function priceRows(date: string, finance: Finance): PriceRow[] {
  const published = new Set(
    (finance.system_direction?.items ?? []).filter((i) => i.systemDirection).map((i) => i.date.slice(0, 13)),
  );
  const ptf = dayValues(finance.k_ptf, date, (i) => i.price);
  const smf = dayValues(finance.smf, date, (i) => i.systemMarginalPrice);
  const up = dayValues(finance.yal, date, (i) => i.upRegulationDelivered);
  const net = dayValues(finance.yal, date, (i) => i.net);
  const down = dayValues(finance.yat, date, (i) => i.downRegulationDelivered);
  return ptf.map((price, hour) => {
    const known = published.has(`${date}T${String(hour).padStart(2, "0")}`);
    return {
      hour,
      ptf: price,
      smf: known ? smf[hour] : null,
      up: known ? up[hour] : null,
      down: known ? down[hour] : null,
      net: known ? net[hour] : null,
    };
  });
}
