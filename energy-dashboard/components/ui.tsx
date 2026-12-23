"use client";

import { AlertTriangle, RotateCw } from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";
import type { ApiError } from "@/lib/api";
import type { Direction } from "@/lib/forecast";
import type { Messages } from "@/lib/i18n";

/** Triangle up for a deficit, down for a surplus, a bar for balanced. Colour only repeats the shape. */
export function DirectionMark({ direction, className = "size-3" }: { direction: Direction; className?: string }) {
  return (
    <svg viewBox="0 0 12 12" className={`shrink-0 ${className}`} aria-hidden="true">
      {direction === "deficit" && <path d="M6 1.5 11.5 10.5H.5Z" fill="var(--deficit)" />}
      {direction === "surplus" && <path d="M6 10.5.5 1.5h11Z" fill="var(--surplus)" />}
      {direction === "balanced" && <path d="M1 5h10v2H1Z" fill="var(--ink-3)" />}
    </svg>
  );
}

export function DirectionLabel({ direction, m }: { direction: Direction; m: Messages }) {
  return (
    <span className="inline-flex items-baseline gap-1.5">
      <DirectionMark direction={direction} className="size-3 self-center" />
      {m.direction[direction]}
    </span>
  );
}

/** A message with an icon: old data, missing data, failed refresh. */
export function Notice({ children }: { children: ReactNode }) {
  return (
    <p className="flex items-start gap-2 rounded-lg bg-warning-soft px-3 py-2 text-sm text-ink" role="status">
      <AlertTriangle className="mt-0.5 size-4 shrink-0 text-warning" aria-hidden="true" />
      {children}
    </p>
  );
}

/** Shown instead of the content when there is no data to show. */
export function Problem({ error, m, onRetry }: { error: ApiError; m: Messages; onRetry: () => void }) {
  return (
    <div className="panel flex flex-col items-start gap-4 p-6" role="alert">
      <p className="max-w-prose">{m.status[error]}</p>
      <button type="button" className="control" onClick={onRetry}>
        <RotateCw className="size-4" aria-hidden="true" />
        {m.status.retry}
      </button>
    </div>
  );
}

/** Keeps the space of the content and explains a long wait after a few seconds. */
export function Loading({ m, isToday, className }: { m: Messages; isToday: boolean; className: string }) {
  const [slow, setSlow] = useState(false);
  useEffect(() => {
    const timer = setTimeout(() => setSlow(true), 4000);
    return () => clearTimeout(timer);
  }, []);
  return (
    <div role="status">
      <p className={slow ? "mb-4 text-sm text-ink-2" : "sr-only"}>
        {slow ? (isToday ? m.status.slow : m.status.slowPast) : m.status.loading}
      </p>
      <div className={`skeleton ${className}`} />
    </div>
  );
}
