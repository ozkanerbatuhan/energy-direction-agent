import assert from "node:assert/strict";
import { test } from "node:test";
import { makeFormat, MESSAGES, pickLang } from "./i18n.ts";

test("a saved language wins over the browser", () => {
  assert.equal(pickLang("en", "tr-TR,tr;q=0.9"), "en");
  assert.equal(pickLang("xx", "tr-TR,tr;q=0.9"), "tr");
});

test("the browser's order decides, English is the fallback", () => {
  assert.equal(pickLang(undefined, "de-DE,de;q=0.9,tr;q=0.8,en;q=0.7"), "tr");
  assert.equal(pickLang(undefined, "en;q=0.5,tr;q=0.6"), "tr");
  assert.equal(pickLang(undefined, "tr;q=0,fr"), "en");
  assert.equal(pickLang(undefined, null), "en");
});

/** Path and type of every text, so that both languages can be compared. */
function shape(value: unknown, path = ""): string[] {
  if (Array.isArray(value)) return [`${path}[${value.length}]`, ...value.flatMap((v, i) => shape(v, `${path}[${i}]`))];
  if (value && typeof value === "object") return Object.entries(value).flatMap(([k, v]) => shape(v, `${path}.${k}`));
  return [`${path}:${typeof value}`];
}

test("both languages have the same texts and none is empty", () => {
  assert.deepEqual(shape(MESSAGES.tr), shape(MESSAGES.en));
  assert.doesNotMatch(JSON.stringify(MESSAGES), /:""/);
});

test("numbers and times follow the language, times are Istanbul times", () => {
  const tr = makeFormat("tr");
  const en = makeFormat("en");
  assert.equal(tr.signed(1234.4), "+1.234");
  assert.equal(en.signed(1234.4), "+1,234");
  assert.equal(en.clock("2026-12-23T04:05:00Z"), "07:05");
  assert.equal(en.clock("2026-12-22T21:00:00Z"), "00:00");
});

test("the load of an outage is in kW", () => {
  assert.equal(makeFormat("en").load(7190), "7.2 MW");
  assert.equal(makeFormat("en").load(640), "640 kW");
});
