/*
 * Shows the notifications of the page, because Chrome on Android only allows them from a
 * service worker. It has no "fetch" handler on purpose: an old page with old forecasts is
 * worse than no page, so nothing is cached.
 */
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (event) => event.waitUntil(self.clients.claim()));

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  event.waitUntil(showOutages());
});

async function showOutages() {
  const [page] = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
  if (!page) return self.clients.openWindow("/?view=outages");
  // A message and not navigate(): loading the page again would turn the notifications off
  page.postMessage("show-outages");
  return page.focus();
}
