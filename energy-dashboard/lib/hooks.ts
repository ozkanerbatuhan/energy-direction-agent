"use client";

import { useCallback, useEffect, useRef, useState, useSyncExternalStore, type RefObject } from "react";
import { fetchJson, type ApiError } from "./api.ts";
import { currentMinute } from "./time.ts";

const RETRY_MS = 20_000;
const MAX_RETRIES = 6;
/** A past day can cost the backend dozens of requests, so days that the reader only clicks past are not loaded. */
const SETTLE_MS = 350;

function subscribeMinute(onChange: () => void) {
  const timer = setInterval(onChange, 10_000);
  return () => clearInterval(timer);
}

/** Current time, rounded down to the minute. Starts with the time of the server so both render the same. */
export function useNow(serverNow: number): number {
  return useSyncExternalStore(subscribeMinute, currentMinute, () => serverNow);
}

type Result<T> = { path: string; data: T | null; error: ApiError | null };

/** Past days that were already loaded, so that going back and forth does not ask the server again. */
const loaded = new Map<string, unknown>();

export type ApiState<T> = {
  data: T | null;
  error: ApiError | null;
  /** Nothing to show yet and no error either. */
  loading: boolean;
  /** The reader pressed refresh and the answer is not here yet. */
  refreshing: boolean;
  /** force: ask the server to fetch from EPİAŞ again instead of answering from its cache */
  reload: (force?: boolean) => void;
};

/**
 * Loads a route of the backend. A null path loads nothing.
 * With pollMs the data is loaded again regularly, but only while the page is visible.
 */
export function useApi<T>(path: string | null, pollMs?: number): ApiState<T> {
  const [result, setResult] = useState<Result<T> | null>(null);
  const [request, setRequest] = useState<{ id: number; path: string | null; force: boolean }>({
    id: 0,
    path: null,
    force: false,
  });
  const [answered, setAnswered] = useState(0);
  const lastAnswered = useRef(0);

  useEffect(() => {
    if (!path) return;
    const asked = request.id !== lastAnswered.current && request.path === path;
    if (!asked && !pollMs && loaded.has(path)) return;

    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout> | undefined;
    let dueAt = 0;
    let failures = 0;

    async function load(force: boolean) {
      dueAt = 0;
      const url = force ? `${path}${path!.includes("?") ? "&" : "?"}refresh=true` : path!;
      const { data, error } = await fetchJson<T>(url, controller.signal);
      if (controller.signal.aborted) return;
      if (data !== null && !pollMs) loaded.set(path!, data);
      setResult((old) => ({ path: path!, data: data ?? (old?.path === path ? old.data : null), error }));
      if (asked) {
        lastAnswered.current = request.id;
        setAnswered(request.id);
      }

      failures = error ? failures + 1 : 0;
      // A past day that the server cannot prepare costs many EPİAŞ requests: only the reader retries it
      const retry = error && failures <= MAX_RETRIES && (pollMs || error !== "server");
      const wait = retry ? RETRY_MS : pollMs;
      if (wait) schedule(wait);
    }

    function schedule(ms: number) {
      dueAt = Date.now() + ms;
      timer = setTimeout(runIfVisible, ms);
    }
    function runIfVisible() {
      if (dueAt && Date.now() >= dueAt - 50 && !document.hidden) {
        clearTimeout(timer);
        void load(false);
      }
    }

    if (asked || pollMs) void load(asked && request.force);
    else timer = setTimeout(() => void load(false), SETTLE_MS);
    document.addEventListener("visibilitychange", runIfVisible);
    return () => {
      controller.abort();
      clearTimeout(timer);
      document.removeEventListener("visibilitychange", runIfVisible);
    };
  }, [path, pollMs, request]);

  const reload = useCallback(
    (force = false) => setRequest((old) => ({ id: old.id + 1, path, force })),
    [path],
  );

  const fresh = result?.path === path ? result : null;
  const data = path ? (fresh?.data ?? (loaded.get(path) as T | undefined) ?? null) : null;
  return {
    data,
    error: fresh?.error ?? null,
    loading: path !== null && data === null && !fresh?.error,
    refreshing: request.id !== answered && request.path === path,
    reload,
  };
}

/** Width of an element in pixels; 0 until it is measured. */
export function useWidth(ref: RefObject<HTMLElement | null>): number {
  const [width, setWidth] = useState(0);
  useEffect(() => {
    if (!ref.current) return;
    const observer = new ResizeObserver(([entry]) => setWidth(Math.round(entry.contentRect.width)));
    observer.observe(ref.current);
    return () => observer.disconnect();
  }, [ref]);
  return width;
}
