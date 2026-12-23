import assert from "node:assert/strict";
import { test } from "node:test";
import { energyRows, priceRows } from "./market.ts";

const DATE = "2026-12-23";
const at = (hour: number) => `${DATE}T${String(hour).padStart(2, "0")}:00:00+03:00`;

test("the newest hour is partial while EPİAŞ is still adding meters to it", () => {
  const plan = { items: [0, 1].map((h) => ({ date: at(h), lep: 40_000 })) };
  const used = { items: [{ date: at(0), consumption: 39_000 }, { date: at(1), consumption: 9_000 }] };
  const rows = energyRows(DATE, plan, used, null, null);
  assert.equal(rows.length, 24);
  assert.deepEqual(rows.map((r) => r.partial).slice(0, 3), [false, true, false]);
  assert.equal(rows[0].productionPlan, null);
});

test("a small part that is missing is noticed too, a normal step is not", () => {
  const last = (values: number[]) => {
    const plan = { items: values.map((_, h) => ({ date: at(h), lep: 35_000 })) };
    const used = { items: values.map((consumption, h) => ({ date: at(h), consumption })) };
    return energyRows(DATE, plan, used, null, null)[values.length - 1].partial;
  };
  assert.equal(last([31_800, 30_800, 27_600]), true);
  assert.equal(last([31_800, 30_800]), false);
  assert.equal(last([31_800]), false);
  assert.equal(last([12_000]), true);
});

test("the production plan is read from the field EPİAŞ uses", () => {
  const rows = energyRows(DATE, null, null, { items: [{ date: at(5), toplam: 31_500 }] }, null);
  assert.equal(rows[5].productionPlan, 31_500);
});

test("zeros of hours that are not published yet do not count as values", () => {
  const rows = priceRows(DATE, {
    k_ptf: { items: [{ date: at(0), price: 2500 }, { date: at(1), price: 2400 }] },
    smf: { items: [{ date: at(0), systemMarginalPrice: 0 }] },
    yal: { items: [0, 1].map((h) => ({ date: at(h), upRegulationDelivered: 0, net: 0 })) },
    system_direction: { items: [{ date: at(0), systemDirection: "Dengede" }] },
  });
  assert.deepEqual([rows[0].ptf, rows[0].smf, rows[0].net], [2500, 0, 0]);
  assert.deepEqual([rows[1].ptf, rows[1].smf, rows[1].net], [2400, null, null]);
});

test("items of other days are ignored", () => {
  const rows = energyRows(DATE, { items: [{ date: "2026-12-22T05:00:00+03:00", lep: 1 }] }, null, null, null);
  assert.ok(rows.every((r) => r.loadPlan === null));
});
