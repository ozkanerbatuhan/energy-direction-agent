import assert from "node:assert/strict";
import { test } from "node:test";
import type { ApiHour } from "./api.ts";
import { buildDayCsv } from "./csv.ts";
import { toHour } from "./forecast.ts";

function hour(values: Partial<ApiHour> = {}): ApiHour {
  return {
    hour: "2026-12-23T07",
    forecast_delta_mw: 1234.5,
    deficit_probability: 0.83,
    realized_delta_mw: 1100.25,
    physical_delta_mw: null,
    outage_mw: 0,
    plan_delta_mw: null,
    reason_parts: { baseline_mw: 0, baseline_days: 7, horizon_h: 1, missing_features: 0 },
    ...values,
  };
}

test("the CSV has a BOM, a plain English header and one row per hour", () => {
  assert.equal(
    buildDayCsv([toHour(hour())]),
    "\uFEFFhour,forecast_direction,probability,expected_mwh,actual_mwh,result\n" +
      "07:00,deficit,0.83,1234.5,1100.25,correct\n",
  );
});

test("unknown actual and result stay empty", () => {
  const csv = buildDayCsv([
    toHour(hour({ hour: "2026-12-23T08", realized_delta_mw: null })),
  ]);
  assert.equal(csv.split("\n")[1], "08:00,deficit,0.83,1234.5,,");
});

test("a surplus hour rounds the probability to four digits", () => {
  const csv = buildDayCsv([
    toHour(
      hour({
        hour: "2026-12-23T09",
        forecast_delta_mw: -500,
        deficit_probability: 0.123456,
        realized_delta_mw: -400,
      }),
    ),
  ]);
  assert.equal(csv.split("\n")[1], "09:00,surplus,0.8765,-500,-400,correct");
});
