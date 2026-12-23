"use client";

import { strengthOf, summarize, type Hour } from "@/lib/forecast";
import type { Format, Messages } from "@/lib/i18n";
import { hourLabel, hourRange } from "@/lib/time";
import { DirectionLabel, DirectionMark } from "./ui";

type Props = { hours: Hour[]; nowHour: number | null; date: string; m: Messages; f: Format };

/** The answer in one sentence: the running hour for today, the score for a past day. */
export default function Summary({ hours, nowHour, date, m, f }: Props) {
  const day = summarize(hours);

  if (nowHour === null) {
    return (
      <section className="panel p-5 sm:p-6">
        <p className="text-sm text-ink-2">{f.day(date)}</p>
        <h1 className="mt-1 text-2xl font-semibold tracking-tight sm:text-3xl">
          {day.lastPublished ? m.summary.pastHeadline(day.hits, day.scored) : m.summary.pastNone}
        </h1>
        <p className="mt-3 max-w-prose text-ink-2">
          {day.lastPublished && `${m.summary.pastDetail(day.deficitHours, day.surplusHours, f.signed(day.net))} `}
          {m.summary.pastBasis}
        </p>
      </section>
    );
  }

  const current = hours[nowHour];
  const next = hours.slice(nowHour + 1, nowHour + 7);
  return (
    <section className="panel grid gap-6 p-5 sm:p-6 lg:grid-cols-[minmax(0,3fr)_minmax(0,2fr)] lg:gap-10">
      <div>
        <p className="text-sm text-ink-2 tabular-nums">
          {f.day(date)}. {m.summary.now(hourRange(nowHour))}
        </p>
        <h1 className="mt-1 flex items-start gap-3 text-2xl font-semibold tracking-tight sm:text-3xl">
          <DirectionMark direction={current.direction} className="mt-1.5 size-5 sm:mt-2 sm:size-6" />
          {m.summary.headline[current.direction][strengthOf(current.confidence)]}
        </h1>
        <p className="mt-3 font-medium tabular-nums">
          {current.confidence !== null && `${m.summary.probability(f.percent(current.confidence))}, `}
          {m.summary.size(f.integer(Math.abs(current.expected)))}
        </p>
        <p className="mt-1 max-w-prose text-ink-2">{m.summary.meaning[current.direction]}</p>
        <p className="mt-4 max-w-prose text-sm text-ink-2">
          {day.scored ? (
            <>
              {m.summary.scoreToday}: <span className="font-medium text-ink">{m.summary.score(day.hits, day.scored)}</span>.
            </>
          ) : (
            `${m.summary.scoreNone}.`
          )}{" "}
          {m.summary.delay}
        </p>
      </div>

      <div>
        <h2 className="text-sm font-semibold">{m.summary.nextHours}</h2>
        {next.length === 0 ? (
          <p className="mt-2 text-sm text-ink-2">{m.summary.dayOver}</p>
        ) : (
          <ol className="mt-1 divide-y divide-line">
            {next.map((h) => (
              <li key={h.key} className="grid grid-cols-[3.5rem_1fr_auto] items-baseline gap-3 py-1.5 text-sm">
                <span className="tabular-nums text-ink-2">{hourLabel(h.hour)}</span>
                <DirectionLabel direction={h.direction} m={m} />
                <span className="tabular-nums">{h.confidence === null ? "" : f.percent(h.confidence)}</span>
              </li>
            ))}
          </ol>
        )}
      </div>
    </section>
  );
}
