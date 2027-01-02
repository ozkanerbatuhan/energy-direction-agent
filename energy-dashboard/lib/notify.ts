/** What `public/sw.js` sends when somebody taps a notification. */
const SHOW_OUTAGES = "show-outages";

/** The service worker that shows the notifications, or null when the browser has none. */
export async function notifier(): Promise<ServiceWorkerRegistration | null> {
  if (!("Notification" in window) || !("serviceWorker" in navigator)) return null;
  try {
    await navigator.serviceWorker.register("/sw.js", { updateViaCache: "none" });
    return await navigator.serviceWorker.ready;
  } catch {
    return null;
  }
}

/** Calls `onTap` when a notification is tapped while this page is open. Returns the cleanup. */
export function onNotificationTap(onTap: () => void): () => void {
  if (!("serviceWorker" in navigator)) return () => {};
  const listener = (event: MessageEvent) => {
    if (event.data === SHOW_OUTAGES) onTap();
  };
  navigator.serviceWorker.addEventListener("message", listener);
  return () => navigator.serviceWorker.removeEventListener("message", listener);
}
