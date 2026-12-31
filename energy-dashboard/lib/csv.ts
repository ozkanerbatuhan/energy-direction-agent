import type { Hour } from "./forecast.ts";
import { hourLabel } from "./time.ts";

/**
 * The shown day as CSV: one row per hour, plain English column names in both
 * languages, numbers with a dot and no thousands separators. The BOM keeps
 * Excel from mangling the file when it opens it.
 */
export function buildDayCsv(hours: Hour[]): string {
  const rows = hours.map((h) =>
    [
      hourLabel(h.hour),
      h.direction,
      h.confidence === null ? "" : Number(h.confidence.toFixed(4)),
      h.expected,
      h.actual ?? "",
      h.hit === null ? "" : h.hit ? "correct" : "wrong",
    ].join(","),
  );
  return [
    "\uFEFFhour,forecast_direction,probability,expected_mwh,actual_mwh,result",
    ...rows,
  ].join("\n") + "\n";
}
