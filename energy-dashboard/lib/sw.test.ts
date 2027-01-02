import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { runInNewContext } from "node:vm";

/** Runs public/sw.js with a fake browser and taps a notification. */
async function tap(openPages: number) {
  const calls: string[] = [];
  const handlers = new Map<string, (event: unknown) => void>();
  const pages = Array.from({ length: openPages }, () => ({
    postMessage: (message: string) => calls.push(`message ${message}`),
    focus: async () => calls.push("focus"),
  }));
  const self = {
    addEventListener: (name: string, handler: (event: unknown) => void) => handlers.set(name, handler),
    clients: {
      matchAll: async () => pages,
      openWindow: async (url: string) => calls.push(`open ${url}`),
    },
  };
  runInNewContext(readFileSync(new URL("../public/sw.js", import.meta.url), "utf8"), { self });

  let done: unknown;
  handlers.get("notificationclick")!({
    notification: { close: () => calls.push("close") },
    waitUntil: (promise: unknown) => (done = promise),
  });
  await done;
  return { calls, handlers };
}

test("a tap on a notification shows the power cuts in the open page", async () => {
  assert.deepEqual((await tap(1)).calls, ["close", "message show-outages", "focus"]);
});

test("a tap opens the power cuts when the page was closed", async () => {
  assert.deepEqual((await tap(0)).calls, ["close", "open /?view=outages"]);
});

test("the service worker does not answer requests, so no old page is shown", async () => {
  assert.equal((await tap(0)).handlers.has("fetch"), false);
});
