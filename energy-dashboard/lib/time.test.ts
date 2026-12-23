import assert from "node:assert/strict";
import { test } from "node:test";
import { dateOf, hourKey, hourRange, shiftDate, validDate } from "./time.ts";

test("hours are Istanbul hours, whatever the time zone of the reader is", () => {
  assert.equal(hourKey(Date.parse("2026-12-23T04:59:59Z")), "2026-12-23T07");
  assert.equal(dateOf(Date.parse("2026-12-22T21:00:00Z")), "2026-12-23");
  assert.equal(hourKey(Date.parse("2026-12-22T21:00:00Z")), "2026-12-23T00");
});

test("shiftDate crosses months and years", () => {
  assert.equal(shiftDate("2027-01-01", -1), "2026-12-31");
  assert.equal(shiftDate("2028-02-28", 1), "2028-02-29");
});

test("validDate accepts only real days up to today", () => {
  const today = "2026-12-23";
  assert.equal(validDate("2026-12-23", today), "2026-12-23");
  for (const bad of ["2026-12-24", "2026-02-30", "yesterday", "", undefined, ["2026-12-20"]]) {
    assert.equal(validDate(bad, today), null, String(bad));
  }
});

test("the last hour of the day ends at midnight", () => {
  assert.equal(hourRange(23), "23:00-00:00");
});
