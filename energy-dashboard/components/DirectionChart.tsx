"use client";

import { Check, X } from "lucide-react";
import { useRef, useState, type PointerEvent } from "react";
import { niceTicks, type Hour } from "@/lib/forecast";
import { useWidth } from "@/lib/hooks";
import type { Format, Messages } from "@/lib/i18n";
import { hourLabel } from "@/lib/time";
import { DirectionMark } from "./ui";

const HEIGHT = 300;
const PAD = { top: 22, right: 4, bottom: 46, left: 48 };

type Props = {
  hours: Hour[];
  /** Hour of the day that runs now, or null for a past day */
  nowHour: number | null;
  m: Messages;
  f: Format;
};

/** Bar from the zero line to a value, with rounded corners only at the value end. */
function bar(x: number, width: number, zero: number, y: number): string {
  const r = Math.min(4, width / 2, Math.abs(zero - y));
  const s = y < zero ? 1 : -1;
  return `M${x} ${zero}V${y + s * r}Q${x} ${y} ${x + r} ${y}H${x + width - r}Q${x + width} ${y} ${x + width} ${y + s * r}V${zero}Z`;
}

/**
 * 24 bars: solid where EPİAŞ has published the hour, light where only the forecast exists.
 * The short line is always the forecast, so both can be compared in a published hour.
 */
export default function DirectionChart({ hours, nowHour, m, f }: Props) {
  const box = useRef<HTMLDivElement>(null);
  const width = useWidth(box);
  const [picked, setPicked] = useState<number | null>(null);
  const [hovered, setHovered] = useState<number | null>(null);

  const shown = hovered ?? picked ?? nowHour ?? 0;
  const current = hours[shown];
  const values = hours.flatMap((h) => (h.actual === null ? [h.expected] : [h.expected, h.actual]));
  const ticks = niceTicks(Math.min(0, ...values), Math.max(0, ...values), 5);
  const [low, high] = [ticks[0], ticks[ticks.length - 1]];
  const plotWidth = Math.max(0, width - PAD.left - PAD.right);
  const plotHeight = HEIGHT - PAD.top - PAD.bottom;
  const slot = plotWidth / 24;
  const barWidth = Math.min(24, slot - Math.max(2, slot * 0.25));
  const y = (value: number) => PAD.top + ((high - value) / (high - low || 1)) * plotHeight;
  const x = (hour: number) => PAD.left + slot * hour;
  const labelEvery = slot < 26 ? 3 : 1;
  const describe = (h: Hour) =>
    `${hourLabel(h.hour)}. ${m.chart.forecast}: ${m.direction[h.direction]}` +
    `${h.confidence === null ? "" : ` ${f.percent(h.confidence)}`}, ${f.signed(h.expected)} MWh. ` +
    `${m.chart.actual}: ${h.actual === null ? m.chart.notPublished : `${f.signed(h.actual)} MWh`}.`;

  const hourAt = (event: PointerEvent<SVGSVGElement>) => {
    const left = event.clientX - event.currentTarget.getBoundingClientRect().left - PAD.left;
    return Math.min(23, Math.max(0, Math.floor(left / slot)));
  };

  if (!hours.length) return <p className="p-6 text-ink-2">{m.chart.empty}</p>;

  return (
    <section className="panel p-4 sm:p-5" aria-labelledby="chart-title">
      <div className="flex flex-wrap items-baseline justify-between gap-x-6 gap-y-2">
        <h2 id="chart-title" className="font-semibold">
          {m.chart.title} <span className="font-normal text-ink-2">({m.chart.unit})</span>
        </h2>
        <ul className="flex flex-wrap gap-x-4 gap-y-1 text-sm text-ink-2">
          <li className="flex items-center gap-1.5">
            <svg viewBox="0 0 16 12" className="h-3 w-4" aria-hidden="true">
              <path d="M0 0h7v12H0Z" fill="var(--deficit)" />
              <path d="M9 0h7v12H9Z" fill="var(--surplus)" />
            </svg>
            {m.chart.actual}
          </li>
          <li className="flex items-center gap-1.5">
            <svg viewBox="0 0 16 12" className="h-3 w-4" aria-hidden="true">
              <path d="M0 2h7v10H0Z" fill="var(--deficit-soft)" />
              <path d="M9 2h7v10H9Z" fill="var(--surplus-soft)" />
              <path d="M0 0h7v2.5H0ZM9 0h7v2.5H9Z" fill="var(--ink)" />
            </svg>
            {m.chart.forecast}
          </li>
          <li className="flex items-center gap-1.5">
            <Check className="size-3.5" aria-hidden="true" /> {m.chart.hit}
          </li>
          <li className="flex items-center gap-1.5">
            <X className="size-3.5" aria-hidden="true" /> {m.chart.miss}
          </li>
        </ul>
      </div>

      <dl className="mt-3 flex min-h-15 flex-wrap items-baseline sm:min-h-0 gap-x-6 gap-y-1 rounded-lg bg-sunken px-3 py-2 text-sm">
        <div className="font-semibold tabular-nums">
          <dt className="sr-only">{m.table.hour}</dt>
          <dd>{hourLabel(current.hour)}</dd>
        </div>
        <div className="flex items-baseline gap-2">
          <dt className="text-ink-2">{m.chart.forecast}</dt>
          <dd className="flex items-baseline gap-1.5">
            <DirectionMark direction={current.direction} className="size-2.5" />
            <span className="font-medium">{m.direction[current.direction]}</span>
            {current.confidence !== null && <span className="tabular-nums">{f.percent(current.confidence)}</span>}
            <span className="tabular-nums text-ink-2">{f.signed(current.expected)} MWh</span>
          </dd>
        </div>
        <div className="flex items-baseline gap-2">
          <dt className="text-ink-2">{m.chart.actual}</dt>
          <dd className="flex items-baseline gap-1.5">
            {current.actualDirection ? (
              <>
                <DirectionMark direction={current.actualDirection} className="size-2.5" />
                <span className="font-medium">{m.direction[current.actualDirection]}</span>
                <span className="tabular-nums text-ink-2">{f.signed(current.actual ?? 0)} MWh</span>
              </>
            ) : (
              <span className="text-ink-2">{m.chart.notPublished}</span>
            )}
          </dd>
        </div>
      </dl>

      <div
        ref={box}
        className="relative mt-2 rounded-lg has-[input:focus-visible]:outline-2 has-[input:focus-visible]:outline-offset-2"
        style={{ height: HEIGHT }}
      >
        {/* A real slider gives keyboard and screen reader access to the 24 hours */}
        <input
          type="range"
          min={0}
          max={23}
          value={picked ?? nowHour ?? 0}
          onChange={(e) => setPicked(Number(e.target.value))}
          aria-label={`${m.chart.pick}. ${m.chart.help}`}
          aria-valuetext={describe(hours[picked ?? nowHour ?? 0])}
          className="sr-only"
        />
        {width > 0 && (
          <svg
            width={width}
            height={HEIGHT}
            aria-hidden="true"
            className="block touch-pan-y select-none"
            onPointerMove={(e) => setHovered(hourAt(e))}
            onPointerLeave={() => setHovered(null)}
            onClick={() => setPicked(shown)}
          >
            {nowHour !== null && (
              <>
                <rect x={x(nowHour)} y={PAD.top} width={slot} height={plotHeight} fill="var(--sunken)" />
                <text
                  x={Math.min(Math.max(x(nowHour) + slot / 2, PAD.left + 18), width - 20)}
                  y={14}
                  textAnchor="middle"
                  className="fill-ink text-xs font-medium"
                >
                  {m.chart.now}
                </text>
              </>
            )}
            {(hovered ?? picked) !== null && (
              <rect
                x={x(shown) + 0.5}
                y={PAD.top}
                width={slot - 1}
                height={plotHeight}
                rx={4}
                fill="none"
                stroke="var(--line-strong)"
              />
            )}

            {ticks.map((tick) => (
              <g key={tick}>
                <line
                  x1={PAD.left}
                  x2={width - PAD.right}
                  y1={y(tick)}
                  y2={y(tick)}
                  stroke={tick === 0 ? "var(--line-strong)" : "var(--line)"}
                />
                <text x={PAD.left - 8} y={y(tick)} dy="0.32em" textAnchor="end" className="fill-ink-2 text-xs tabular-nums">
                  {f.signed(tick)}
                </text>
              </g>
            ))}

            {hours.map((h) => {
              const left = x(h.hour) + (slot - barWidth) / 2;
              const value = h.actual ?? h.expected;
              const kind = value > 0 ? "deficit" : "surplus";
              return (
                <g key={h.key}>
                  {Math.abs(y(value) - y(0)) > 0.5 && (
                    <path
                      d={bar(left, barWidth, y(0), y(value))}
                      fill={`var(--${kind}${h.actual === null ? "-soft" : ""})`}
                    />
                  )}
                  <rect
                    x={left - 2}
                    y={y(h.expected) - 1.5}
                    width={barWidth + 4}
                    height={3}
                    fill="var(--ink)"
                    stroke="var(--surface)"
                    strokeWidth={h.actual === null ? 0 : 1.5}
                    paintOrder="stroke"
                  />
                  {h.hour % labelEvery === 0 && (
                    <text
                      x={x(h.hour) + slot / 2}
                      y={HEIGHT - PAD.bottom + 18}
                      textAnchor="middle"
                      className="fill-ink-2 text-xs tabular-nums"
                    >
                      {String(h.hour).padStart(2, "0")}
                    </text>
                  )}
                  {h.hit !== null && (
                    <Result x={x(h.hour) + slot / 2} y={HEIGHT - 14} size={Math.min(14, slot)} hit={h.hit} />
                  )}
                </g>
              );
            })}

            {high > 0 && <RegionLabel x={width - PAD.right - 2} y={PAD.top + 12} text={m.chart.above} />}
            {low < 0 && <RegionLabel x={width - PAD.right - 2} y={HEIGHT - PAD.bottom - 6} text={m.chart.below} />}
          </svg>
        )}
      </div>
    </section>
  );
}

/** Says which side of the zero line is which. Has a halo, because bars can run under it. */
function RegionLabel({ x, y, text }: { x: number; y: number; text: string }) {
  return (
    <text
      x={x}
      y={y}
      textAnchor="end"
      stroke="var(--surface)"
      strokeWidth={4}
      paintOrder="stroke"
      className="fill-ink-2 text-xs font-medium"
    >
      {text}
    </text>
  );
}

function Result({ x, y, size, hit }: { x: number; y: number; size: number; hit: boolean }) {
  const Icon = hit ? Check : X;
  return (
    <Icon
      x={x - size / 2}
      y={y - size / 2}
      width={size}
      height={size}
      strokeWidth={hit ? 2 : 3}
      color={hit ? "var(--ink-3)" : "var(--ink)"}
    />
  );
}
