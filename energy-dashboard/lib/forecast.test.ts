import assert from "node:assert/strict";
import { test } from "node:test";
import type { ApiHour } from "./api.ts";
import { missingInputsLabel, mostlyMissing, niceTicks, strengthOf, summarize, toHour } from "./forecast.ts";

function hour(values: Partial<ApiHour> = {}, missing = 0): ApiHour {
  return {
    hour: "2026-12-23T07",
    forecast_delta_mw: 0,
    deficit_probability: 0.5,
    realized_delta_mw: null,
    physical_delta_mw: null,
    outage_mw: 0,
    plan_delta_mw: null,
    reason_parts: { baseline_mw: 0, baseline_days: 7, horizon_h: 1, missing_features: missing },
    ...values,
  };
}

test("the direction comes from the probability, not from the sign of the size", () => {
  const h = toHour(hour({ deficit_probability: 0.3, forecast_delta_mw: 120 }));
  assert.equal(h.direction, "surplus");
  assert.equal(h.confidence, 0.7);
  assert.equal(h.hour, 7);
});

test("without a model the sign of the size is the direction", () => {
  const h = toHour(hour({ deficit_probability: null, forecast_delta_mw: -5 }));
  assert.equal(h.direction, "surplus");
  assert.equal(h.confidence, null);
});

test("unpublished and exactly balanced hours are not scored", () => {
  const p = { deficit_probability: 0.8 };
  const hours = [
    toHour(hour({ ...p, realized_delta_mw: 300 })),
    toHour(hour({ ...p, realized_delta_mw: -100 })),
    toHour(hour({ ...p, realized_delta_mw: 0 })),
    toHour(hour(p)),
  ];
  assert.deepEqual(hours.map((h) => h.hit), [true, false, null, null]);
  const day = summarize(hours);
  assert.deepEqual([day.hits, day.scored, day.deficitHours, day.surplusHours, day.net], [1, 2, 1, 1, 200]);
  assert.equal(day.lastPublished, hours[2]);
});

test("the wording follows the confidence", () => {
  assert.deepEqual([null, 0.54, 0.55, 0.69, 0.7].map(strengthOf), ["unsure", "unsure", "likely", "likely", "veryLikely"]);
});

test("a day counts as mostly missing when more than half of its hours lack inputs", () => {
  const good = toHour(hour());
  const bad = toHour(hour({}, 25));
  assert.equal(mostlyMissing([good, bad], 31), false);
  assert.equal(mostlyMissing([good, bad, bad], null), true);
});

test("missing inputs show the total only when the API sends it", () => {
  assert.equal(missingInputsLabel(3, 31), "3 / 31");
  assert.equal(missingInputsLabel(3, null), "3");
});

test("axis ticks are round, cover the range and contain zero", () => {
  const ticks = niceTicks(-1830, 2410);
  assert.ok(ticks[0] <= -1830 && ticks[ticks.length - 1] >= 2410);
  assert.ok(ticks.includes(0));
  assert.deepEqual(ticks, [-2000, -1000, 0, 1000, 2000, 3000]);
  assert.deepEqual(niceTicks(0, 0), [0]);
});
