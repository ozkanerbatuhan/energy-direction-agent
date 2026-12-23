"use client";

import { useRef, useState, type PointerEvent } from "react";
import { niceTicks } from "@/lib/forecast";
import { useWidth } from "@/lib/hooks";
import type { Format } from "@/lib/i18n";
import { hourLabel } from "@/lib/time";

const HEIGHT = 220;
const PAD = { top: 12, right: 10, bottom: 26, left: 52 };

export type Series = {
  name: string;
  /** 24 values, null where nothing is published */
  values: (number | null)[];
  /** The plan is drawn in grey, what really happened in colour */
  kind: "plan" | "actual";
};

const COLOUR = { plan: "var(--ink-3)", actual: "var(--actual)" };

/** Path through the known values; a gap in the data is a gap in the line. */
function path(values: (number | null)[], x: (h: number) => number, y: (v: number) => number): string {
  return values
    .map((v, h) => (v === null ? "" : `${h > 0 && values[h - 1] !== null ? "L" : "M"}${x(h)} ${y(v)}`))
    .join("");
}

/** Two lines over the 24 hours of a day. The table below the chart carries the same numbers. */
export default function LineChart({ series, unit, f, label }: { series: Series[]; unit: string; f: Format; label: string }) {
  const box = useRef<HTMLDivElement>(null);
  const width = useWidth(box);
  const [hovered, setHovered] = useState<number | null>(null);

  const known = series.flatMap((s) => s.values.filter((v) => v !== null));
  const min = Math.min(...known);
  const max = Math.max(...known);
  const ticks = niceTicks(min, max === min ? min + 1 : max, 4);
  const [low, high] = [ticks[0], ticks[ticks.length - 1]];
  const x = (hour: number) => PAD.left + (hour / 23) * Math.max(0, width - PAD.left - PAD.right);
  const y = (value: number) => PAD.top + ((high - value) / (high - low || 1)) * (HEIGHT - PAD.top - PAD.bottom);
  const lastHour = Math.max(...series.map((s) => s.values.findLastIndex((v) => v !== null)));
  const hour = hovered ?? Math.max(0, lastHour);

  const hourAt = (event: PointerEvent<SVGSVGElement>) => {
    const left = event.clientX - event.currentTarget.getBoundingClientRect().left - PAD.left;
    return Math.min(23, Math.max(0, Math.round((left / (width - PAD.left - PAD.right)) * 23)));
  };

  return (
    <div>
      <dl className="flex flex-wrap gap-x-5 gap-y-1 text-sm">
        <div className="font-semibold tabular-nums">
          <dt className="sr-only">{label}</dt>
          <dd>{hourLabel(hour)}</dd>
        </div>
        {series.map((s) => (
          <div key={s.name} className="flex items-center gap-1.5">
            <svg viewBox="0 0 16 4" className="h-1 w-4" aria-hidden="true">
              <path d="M0 2h16" stroke={COLOUR[s.kind]} strokeWidth={3} />
            </svg>
            <dt className="text-ink-2">{s.name}</dt>
            <dd className="font-medium tabular-nums">
              {s.values[hour] === null || s.values[hour] === undefined ? "-" : f.integer(s.values[hour])}
            </dd>
          </div>
        ))}
        <div className="text-ink-2">
          <dt className="sr-only">MWh / TL</dt>
          <dd>{unit}</dd>
        </div>
      </dl>
      <div ref={box} className="mt-2" style={{ height: HEIGHT }}>
        {width > 0 && known.length > 0 && (
          <svg
            width={width}
            height={HEIGHT}
            aria-hidden="true"
            className="block touch-pan-y select-none"
            onPointerMove={(e) => setHovered(hourAt(e))}
            onPointerLeave={() => setHovered(null)}
          >
            {ticks.map((tick) => (
              <g key={tick}>
                <line x1={PAD.left} x2={width - PAD.right} y1={y(tick)} y2={y(tick)} stroke="var(--line)" />
                <text x={PAD.left - 8} y={y(tick)} dy="0.32em" textAnchor="end" className="fill-ink-2 text-xs tabular-nums">
                  {f.integer(tick)}
                </text>
              </g>
            ))}
            {[0, 3, 6, 9, 12, 15, 18, 21, 23].map((h) => (
              <text key={h} x={x(h)} y={HEIGHT - 6} textAnchor="middle" className="fill-ink-2 text-xs tabular-nums">
                {String(h).padStart(2, "0")}
              </text>
            ))}
            {hovered !== null && (
              <line x1={x(hour)} x2={x(hour)} y1={PAD.top} y2={HEIGHT - PAD.bottom} stroke="var(--line-strong)" />
            )}
            {series.map((s) => (
              <path
                key={s.name}
                d={path(s.values, x, y)}
                fill="none"
                stroke={COLOUR[s.kind]}
                strokeWidth={2}
                strokeLinejoin="round"
                strokeLinecap="round"
              />
            ))}
            {series.map((s) => {
              const at = hovered === null ? s.values.findLastIndex((v) => v !== null) : hour;
              const value = s.values[at];
              return value === null || value === undefined ? null : (
                <circle key={s.name} cx={x(at)} cy={y(value)} r={4} fill={COLOUR[s.kind]} stroke="var(--surface)" strokeWidth={2} />
              );
            })}
          </svg>
        )}
      </div>
    </div>
  );
}
