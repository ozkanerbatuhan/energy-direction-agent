"use client";

import { Zap } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { LANG_COOKIE, LANGS, makeFormat, MESSAGES, type Lang } from "@/lib/i18n";
import type { Outages, Prediction } from "@/lib/api";
import {
  cutKey,
  newLargeCuts,
  outageRows,
  readOutageFilters,
  reasonOf,
  writeOutageFilters,
  type OutageFilters,
  type OutageRow,
} from "@/lib/outages";
import { useApi, useNow } from "@/lib/hooks";
import { notifier, onNotificationTap } from "@/lib/notify";
import { dateOf, validDate } from "@/lib/time";
import { VIEWS, toView, type View } from "@/lib/views";
import ForecastView from "./ForecastView";
import MarketView from "./MarketView";
import OutagesView from "./OutagesView";
import Toolbar from "./Toolbar";
import { Notice } from "./ui";

const REPOSITORY = "https://github.com/ozkanerbatuhan/energy-direction-agent";
const POLL_MS = 5 * 60_000;
const OUTAGES_POLL_MS = 10 * 60_000;
/** The backend calculates every 15 minutes; three missed rounds mean that something is wrong. */
const OLD_MS = 45 * 60_000;

type Props = { initialLang: Lang; initialDate: string | null; initialView: View; initialOutageFilters: OutageFilters; serverNow: number };

/** Keeps date, view and the power-cut filters in the address, so a day can be shared as a link. */
function writeAddress(date: string | null, view: View, filters: OutageFilters, push = false) {
  const params = new URLSearchParams();
  if (date) params.set("date", date);
  if (view !== "forecast") params.set("view", view);
  if (view === "outages") writeOutageFilters(params, filters);
  const query = params.toString();
  const url = query ? `?${query}` : window.location.pathname;
  if (push) {
    window.history.pushState(null, "", url);
  } else {
    window.history.replaceState(null, "", url);
  }
}

/** Remembers the language for the next visit and updates what lives outside of React. */
function applyLang(lang: Lang) {
  document.cookie = `${LANG_COOKIE}=${lang}; path=/; max-age=31536000; samesite=lax`;
  document.documentElement.lang = lang;
  document.title = MESSAGES[lang].metaTitle;
}

export default function Dashboard({ initialLang, initialDate, initialView, initialOutageFilters, serverNow }: Props) {
  const [lang, setLang] = useState(initialLang);
  const [view, setView] = useState(initialView);
  const [outageFilters, setOutageFilters] = useState(initialOutageFilters);
  // null = follow today, also when midnight passes while the page is open
  const [pickedDate, setPickedDate] = useState(initialDate);
  const now = useNow(serverNow);

  const m = MESSAGES[lang];
  const f = makeFormat(lang);
  const today = dateOf(now);
  const date = pickedDate ?? today;
  const isToday = date === today;
  const pollMs = isToday ? POLL_MS : undefined;

  useEffect(() => {
    const onPopState = () => {
      const params = new URLSearchParams(window.location.search);
      const nextDate = params.get("date");
      const valid = validDate(nextDate, today);
      setPickedDate(valid === today ? null : valid);
      setView(toView(params.get("view")));
      setOutageFilters(readOutageFilters(params));
    };
    window.addEventListener("popstate", onPopState);
    return () => window.removeEventListener("popstate", onPopState);
  }, [today]);

  useEffect(
    () =>
      onNotificationTap(() => {
        // The notifications are about the cuts of today
        setPickedDate(null);
        setView("outages");
        writeAddress(null, "outages", outageFilters);
      }),
    [outageFilters],
  );

  const prediction = useApi<Prediction>(view === "forecast" ? `/api/v1/prediction?date=${date}` : null, pollMs);

  // Notifications live above the views: switching the view or passing midnight
  // must not turn them off, and they keep loading in a background tab.
  const [notifyOn, setNotifyOn] = useState(false);
  const [notifyProblem, setNotifyProblem] = useState<"blocked" | "unsupported" | null>(null);
  const seenCuts = useRef<Set<string>>(new Set());
  const notifierRef = useRef<ServiceWorkerRegistration | null>(null);
  const outagesDate = view === "outages" ? date : today;
  const outages = useApi<Outages>(
    view === "outages" || notifyOn ? `/api/v1/raw-data/outages?date=${outagesDate}` : null,
    (notifyOn && outagesDate === today) || isToday ? OUTAGES_POLL_MS : undefined,
    notifyOn,
  );

  useEffect(() => {
    // Looking at a past day pauses the notifications until today is shown again
    if (!notifyOn || !outages.data || outagesDate !== today) return;
    for (const row of newLargeCuts(outageRows(outages.data), seenCuts.current)) {
      seenCuts.current.add(cutKey(row));
      void notifierRef.current?.showNotification(m.outages.notifyTitle(`${row.province} ${row.district}`), {
        body: m.outages.notifyBody(f.integer(row.effectedSubscribers ?? 0), reasonOf(row)),
        icon: "/icon.png",
      });
    }
  }, [notifyOn, outages.data, outagesDate, today, m, f]);

  async function toggleNotifications(rows: OutageRow[]) {
    if (notifyOn) return setNotifyOn(false);
    if (!("Notification" in window)) return setNotifyProblem("unsupported");
    if ((await Notification.requestPermission()) !== "granted") return setNotifyProblem("blocked");
    notifierRef.current = await notifier();
    try {
      if (!notifierRef.current) return setNotifyProblem("unsupported");
      await notifierRef.current.showNotification(m.title, { body: m.outages.notifyHelp, icon: "/icon.png" });
    } catch {
      return setNotifyProblem("unsupported");
    }
    setNotifyProblem(null);
    seenCuts.current = new Set(rows.map(cutKey));
    setNotifyOn(true);
  }

  function changeLang(next: Lang) {
    applyLang(next);
    setLang(next);
  }
  function changeDate(next: string) {
    const picked = next === today ? null : next;
    setPickedDate(picked);
    writeAddress(picked, view, outageFilters);
  }
  function changeView(next: View) {
    setView(next);
    writeAddress(pickedDate, next, outageFilters);
  }
  function changeOutageFilters(next: OutageFilters) {
    setOutageFilters(next);
    writeAddress(pickedDate, view, next, true);
  }

  const calculatedAt = isToday ? prediction.data?.calculated_at : undefined;
  // A finished day does not change any more
  const canRefresh =
    view === "forecast" &&
    prediction.data !== null &&
    (isToday || prediction.data.hourly_predictions.some((h) => h.realized_delta_mw === null));
  const isOld = calculatedAt !== undefined && now - Date.parse(calculatedAt) > OLD_MS;

  return (
    <div className="mx-auto flex min-h-dvh max-w-6xl flex-col px-4 sm:px-6">
      <a
        href="#content"
        className="control sr-only focus:not-sr-only focus:absolute focus:top-2 focus:left-2 focus:z-10 focus:inline-flex"
      >
        {m.skipToContent}
      </a>

      <header className="grid grid-cols-[1fr_auto] items-center gap-x-4 gap-y-1 pt-6 pb-4">
        <p className="flex items-center gap-2 font-semibold">
          <Zap className="size-5" aria-hidden="true" />
          {m.title}
        </p>
        <p className="col-span-2 row-start-2 text-sm text-ink-2 sm:col-span-1">{m.tagline}</p>
        <div className="flex items-center gap-4 text-sm sm:row-span-2">
          <a className="link max-sm:hidden" href={REPOSITORY}>
            {m.sourceCode}
          </a>
          <div role="group" aria-label={m.language} className="flex rounded-lg border border-line-strong bg-surface p-0.5">
            {LANGS.map((code) => (
              <button
                key={code}
                type="button"
                lang={code}
                aria-pressed={lang === code}
                onClick={() => changeLang(code)}
                className="min-h-9 min-w-10 rounded-md px-2 text-ink-2 hover:text-ink aria-pressed:bg-ink aria-pressed:text-page"
              >
                {code.toUpperCase()}
              </button>
            ))}
          </div>
        </div>
      </header>

      <nav aria-label={m.views.label} className="flex gap-5 border-b border-line">
        {VIEWS.map((name) => (
          <button
            key={name}
            type="button"
            aria-current={view === name ? "page" : undefined}
            onClick={() => changeView(name)}
            className="-mb-px min-h-11 border-b-2 border-transparent text-sm text-ink-2 hover:text-ink aria-[current=page]:border-ink aria-[current=page]:font-medium aria-[current=page]:text-ink"
          >
            {m.views[name]}
          </button>
        ))}
      </nav>

      <Toolbar date={date} today={today} m={m} onDate={changeDate}>
        {view === "forecast" && calculatedAt && !isOld && (
          <p className="text-sm text-ink-2 tabular-nums">{m.toolbar.calculated(f.clock(calculatedAt))}</p>
        )}
        {canRefresh && (
          <button
            type="button"
            className="control"
            disabled={prediction.refreshing}
            onClick={prediction.reload}
          >
            {prediction.refreshing ? m.toolbar.refreshing : m.toolbar.refresh}
          </button>
        )}
      </Toolbar>

      <main id="content" className="flex-1 pb-12">
        {view === "forecast" && (
          <>
            <div className="mb-4 grid gap-2 empty:hidden">
              {isOld && calculatedAt && <Notice>{m.toolbar.old(f.clock(calculatedAt))}</Notice>}
              {prediction.data && prediction.error && <Notice>{m.status.refreshFailed}</Notice>}
              {isToday && !!prediction.data?.stale_fields?.length && <Notice>{m.toolbar.stale}</Notice>}
            </div>
            <ForecastView key={date} state={prediction} date={date} now={now} isToday={isToday} m={m} f={f} />
          </>
        )}
        {view === "market" && <MarketView key={date} date={date} isToday={isToday} pollMs={pollMs} m={m} f={f} />}
        {view === "outages" && (
          <OutagesView
            key={date}
            date={date}
            now={now}
            isToday={isToday}
            state={outages}
            notifications={{ on: notifyOn, problem: notifyProblem, onToggle: toggleNotifications }}
            filters={outageFilters}
            onFiltersChange={changeOutageFilters}
            m={m}
            f={f}
          />
        )}
      </main>

      <footer className="flex flex-wrap justify-between gap-x-8 gap-y-2 border-t border-line py-6 text-sm text-ink-2">
        <p>
          {m.footer.source} {m.footer.disclaimer}
        </p>
        <p>
          <a className="link" href={`${REPOSITORY}/issues`}>
            {m.footer.contribute}
          </a>
        </p>
      </footer>
    </div>
  );
}
