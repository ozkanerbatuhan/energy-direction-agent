import type { ApiHour } from "./api.ts";

export type Direction = "deficit" | "surplus" | "balanced";

export type Hour = {
  /** "2026-12-23T07" */
  key: string;
  hour: number;
  direction: Direction;
  /** Probability of the predicted direction, 0.5 to 1. Null without a trained model. */
  confidence: number | null;
  /** Forecast net balancing instruction in MWh. Positive = deficit. */
  expected: number;
  /** Published net balancing instruction in MWh. Null until EPİAŞ publishes it. */
  actual: number | null;
  actualDirection: Direction | null;
  /** Was the direction right? Null while unknown, and for hours that ended exactly balanced. */
  hit: boolean | null;
  source: ApiHour;
};

export const directionOf = (value: number): Direction => (value > 0 ? "deficit" : value < 0 ? "surplus" : "balanced");

export function toHour(source: ApiHour): Hour {
  const p = source.deficit_probability;
  const direction = p === null ? directionOf(source.forecast_delta_mw) : directionOf(p - 0.5);
  const actual = source.realized_delta_mw;
  const actualDirection = actual === null ? null : directionOf(actual);
  return {
    key: source.hour,
    hour: Number(source.hour.slice(11, 13)),
    direction,
    confidence: p === null ? null : Math.max(p, 1 - p),
    expected: source.forecast_delta_mw,
    actual,
    actualDirection,
    hit: actualDirection === null || actualDirection === "balanced" ? null : actualDirection === direction,
    source,
  };
}

export type DaySummary = {
  hits: number;
  scored: number;
  deficitHours: number;
  surplusHours: number;
  net: number;
  lastPublished: Hour | null;
};

export function summarize(hours: Hour[]): DaySummary {
  const scored = hours.filter((h) => h.hit !== null);
  const published = hours.filter((h) => h.actual !== null);
  return {
    hits: scored.filter((h) => h.hit).length,
    scored: scored.length,
    deficitHours: published.filter((h) => h.actualDirection === "deficit").length,
    surplusHours: published.filter((h) => h.actualDirection === "surplus").length,
    net: published.reduce((sum, h) => sum + (h.actual ?? 0), 0),
    lastPublished: published.at(-1) ?? null,
  };
}

export type Strength = "unsure" | "likely" | "veryLikely";

/** In the walk-forward test the model was right about 53% of the time below 0.55 and 75% above 0.7. */
export function strengthOf(confidence: number | null): Strength {
  if (confidence === null || confidence < 0.55) return "unsure";
  return confidence < 0.7 ? "likely" : "veryLikely";
}

/** "3 / 31" when the API sends the model input count, else just "3". */
export const missingInputsLabel = (missing: number, total: number | null): string =>
  total === null ? `${missing}` : `${missing} / ${total}`;

/** With more than a third of the inputs missing, the forecast says little.
 * Older backends do not send the total, so fall back to 10 there. */
export const manyMissingInputs = (missing: number, total: number | null): boolean =>
  missing > (total === null ? 10 : total / 3);

/** With this many inputs missing, the forecast says little. */
export const MANY_MISSING = 10;

export const mostlyMissing = (hours: Hour[]): boolean =>
  hours.filter((h) => (h.source.reason_parts.missing_features ?? 0) >= MANY_MISSING).length > hours.length / 2;

/** Round axis ticks that cover min..max and always include zero when the range does. */
export function niceTicks(min: number, max: number, count = 5): number[] {
  if (min === max) return [min];
  const raw = (max - min) / count;
  const power = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * power).find((s) => s >= raw) ?? raw;
  const first = Math.floor(min / step);
  const last = Math.ceil(max / step);
  return Array.from({ length: last - first + 1 }, (_, i) => Number(((first + i) * step).toFixed(6)));
}
