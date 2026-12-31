import assert from "node:assert/strict";
import { test } from "node:test";
import type { Outage } from "./api.ts";
import {
  cutKey,
  isOngoing,
  newLargeCuts,
  outageRows,
  readOutageFilters,
  reasonOf,
  selectOutages,
  writeOutageFilters,
} from "./outages.ts";

const cut = (id: number, province: string, effectedSubscribers: number | null, hourlyLoadAvg: number | null): Outage => ({
  id,
  province,
  district: "Merkez",
  distributionCompanyName: null,
  startTime: `2026-12-23T0${id}:00:00+03:00`,
  endTime: `2026-12-23T1${id}:00:00+03:00`,
  reason: null,
  effectedSubscribers,
  hourlyLoadAvg,
});

const rows = outageRows({
  planned: { items: [cut(3, "ANKARA", 50, null), cut(1, "İZMİR", 900, 200)] },
  unplanned: { items: [cut(2, "ANKARA", null, 700)] },
});
const ids = (filter: Parameters<typeof selectOutages>[1]) => selectOutages(rows, filter).map((r) => r.id);

test("cuts can be ordered and filtered", () => {
  assert.deepEqual(ids({ kind: "all", province: "", order: "subscribers" }), [1, 3, 2]);
  assert.deepEqual(ids({ kind: "all", province: "", order: "load" }), [2, 1, 3]);
  assert.deepEqual(ids({ kind: "all", province: "", order: "start" }), [1, 2, 3]);
  assert.deepEqual(ids({ kind: "planned", province: "ANKARA", order: "start" }), [3]);
});

test("a cut is ongoing from its start until just before its end", () => {
  assert.equal(isOngoing(rows[0], Date.parse("2026-12-23T03:00:00+03:00")), true);
  assert.equal(isOngoing(rows[0], Date.parse("2026-12-23T13:00:00+03:00")), false);
});

test("a reason that is only a dash is no reason", () => {
  const reasons = [" - ", null, "-Yatırım Kapsamı - Tesis"].map((reason) => reasonOf({ ...rows[0], reason }));
  assert.deepEqual(reasons, ["", "", "Yatırım Kapsamı - Tesis"]);
});

test("a missing list is an empty list", () => {
  assert.deepEqual(outageRows({ planned: null }), []);
});

test("power-cut filters round-trip through the address", () => {
  const params = new URLSearchParams("date=2026-12-24&view=outages");
  writeOutageFilters(params, { kind: "unplanned", province: "İZMİR", order: "start" });
  assert.equal(params.get("date"), "2026-12-24");
  assert.deepEqual(readOutageFilters(params), { kind: "unplanned", province: "İZMİR", order: "start" });
});

test("the default power-cut filters stay out of the address", () => {
  const params = new URLSearchParams("kind=planned&province=ANKARA&order=load");
  writeOutageFilters(params, { kind: "all", province: "", order: "subscribers" });
  assert.equal(params.toString(), "");
  assert.deepEqual(readOutageFilters(params), { kind: "all", province: "", order: "subscribers" });
});

test("unknown power-cut filter values fall back to the defaults", () => {
  const params = new URLSearchParams("kind=banana&order=sideways");
  assert.deepEqual(readOutageFilters(params), { kind: "all", province: "", order: "subscribers" });
});

test("only new large cuts are reported, once", () => {
  const all = outageRows({
    planned: { items: [cut(1, "İZMİR", 1500, null), cut(2, "ANKARA", 999, null)] },
    unplanned: { items: [cut(1, "İZMİR", 2000, null), cut(3, "ANKARA", null, null)] },
  });
  const seen = new Set<string>();
  const fresh = newLargeCuts(all, seen);
  // the planned and the unplanned cut with id 1 are two cuts, the small and the unknown one are left out
  assert.deepEqual(fresh.map(cutKey), ["planned-1", "unplanned-1"]);
  for (const row of fresh) seen.add(cutKey(row));
  assert.deepEqual(newLargeCuts(all, seen), []);
});
