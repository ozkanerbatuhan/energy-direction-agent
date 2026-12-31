"use client";

import { Check, ChevronDown, Download, X } from "lucide-react";
import { Fragment, useState } from "react";
import { missingInputsLabel, type Hour } from "@/lib/forecast";
import type { Format, Messages } from "@/lib/i18n";
import { buildDayCsv } from "@/lib/csv";
import { hourLabel } from "@/lib/time";
import { DirectionLabel } from "./ui";

type Props = { hours: Hour[]; date: string; nowHour: number | null; m: Messages; f: Format; inputCount: number | null };

function Result({ hour, m }: { hour: Hour; m: Messages }) {
  if (hour.actual === null) return <span className="text-ink-3">{m.table.pending}</span>;
  if (hour.hit === null) return <span className="text-ink-2">{m.table.even}</span>;
  return (
    <span className={`inline-flex items-baseline gap-1.5 ${hour.hit ? "" : "font-semibold"}`}>
      {hour.hit ? <Check className="size-4 self-center" aria-hidden="true" /> : <X className="size-4 self-center" aria-hidden="true" />}
      {hour.hit ? m.table.hit : m.table.miss}
    </span>
  );
}

function Details({ hour, m, f, inputCount }: { hour: Hour; m: Messages; f: Format; inputCount: number | null }) {
  const { source } = hour;
  const why = source.reason_parts;
  const energy = (value: number | null) => (value === null ? m.table.unknown : `${f.signed(value)} MWh`);
  const rows: [string, string][] = [
    [m.table.expected, f.signed(hour.expected)],
    [m.table.lastDays(why.baseline_days), energy(why.baseline_days ? why.baseline_mw : null)],
    [m.table.plan, energy(source.plan_delta_mw)],
    [m.table.physical, energy(source.physical_delta_mw)],
    [m.table.outages, f.load(source.outage_mw * 1000)],
  ];
  if (why.horizon_h) rows.push([m.table.horizon, m.table.hours(why.horizon_h)]);
  if (why.missing_features) rows.push([m.table.missing, missingInputsLabel(why.missing_features, inputCount)]);
  return (
    <dl className="grid gap-x-8 gap-y-1 px-4 pt-1 pb-4 text-sm sm:grid-cols-2 sm:px-5">
      {rows.map(([name, value]) => (
        <div key={name} className="flex justify-between gap-4 border-b border-line py-1">
          <dt className="text-ink-2">{name}</dt>
          <dd className="text-right tabular-nums">{value}</dd>
        </div>
      ))}
    </dl>
  );
}

export default function HourTable({ hours, date, nowHour, m, f, inputCount }: Props) {
  const downloadCsv = () => {
    const url = URL.createObjectURL(new Blob([buildDayCsv(hours)], { type: "text/csv;charset=utf-8" }));
    const link = document.createElement("a");
    link.href = url;
    link.download = `energy-direction-${date}.csv`;
    link.click();
     URL.revokeObjectURL(url); };
  const [open, setOpen] = useState<number | null>(null);
  return (
    <section className="panel overflow-hidden" aria-labelledby="hours-title">
      <div className="flex items-center justify-between gap-4 px-4 pt-4 pb-2 sm:px-5"><h2 id="hours-title" className="font-semibold">
        {m.table.title}
      </h2><button type="button" onClick={downloadCsv} className="inline-flex items-center gap-1.5 rounded-full border border-line bg-surface px-3 py-1.5 text-sm text-ink-2 transition-colors hover:text-ink"><Download className="size-4" aria-hidden="true" /> {m.table.downloadCsv}</button></div>
      <table className="w-full text-sm">
        <thead className="border-b border-line text-left text-ink-2">
          <tr>
            <th scope="col" className="py-2 pl-4 font-normal sm:pl-5">{m.table.hour}</th>
            <th scope="col" className="px-2 py-2 font-normal">{m.table.forecast}</th>
            <th scope="col" className="hidden px-2 py-2 text-right font-normal sm:table-cell">{m.table.expected}</th>
            <th scope="col" className="px-2 py-2 text-right font-normal">{m.table.actual}</th>
            <th scope="col" className="hidden px-2 py-2 pl-6 font-normal sm:table-cell">{m.table.result}</th>
            <th scope="col" className="w-12 pr-2">
              <span className="sr-only">{m.table.details("")}</span>
            </th>
          </tr>
        </thead>
        <tbody>
          {hours.map((h) => {
            const label = hourLabel(h.hour);
            const isOpen = open === h.hour;
            return (
              <Fragment key={h.key}>
                <tr className={`border-t border-line first:border-t-0 ${h.hour === nowHour ? "bg-sunken" : ""}`}>
                  <th scope="row" className="py-1 pl-4 text-left font-medium tabular-nums sm:pl-5">
                    {label}
                    {h.hour === nowHour && <span className="ml-2 hidden font-normal text-ink-2 sm:inline">{m.chart.now}</span>}
                  </th>
                  <td className="px-2 py-1">
                    <span className="flex flex-wrap items-baseline gap-x-2">
                      <DirectionLabel direction={h.direction} m={m} />
                      {h.confidence !== null && <span className="tabular-nums text-ink-2">{f.percent(h.confidence)}</span>}
                    </span>
                  </td>
                  <td className="hidden px-2 py-1 text-right tabular-nums sm:table-cell">{f.signed(h.expected)}</td>
                  <td className="px-2 py-1 text-right tabular-nums">
                    {h.actual === null ? <span className="text-ink-3">-</span> : f.signed(h.actual)}
                    {h.hit !== null && (
                      <span className="block text-ink-2 sm:hidden">
                        <Result hour={h} m={m} />
                      </span>
                    )}
                  </td>
                  <td className="hidden px-2 py-1 pl-6 sm:table-cell">
                    <Result hour={h} m={m} />
                  </td>
                  <td className="pr-2 text-right">
                    <button
                      type="button"
                      aria-expanded={isOpen}
                      aria-controls={`hour-${h.hour}`}
                      aria-label={m.table.details(label)}
                      onClick={() => setOpen(isOpen ? null : h.hour)}
                      className="inline-grid size-10 place-items-center rounded-lg text-ink-2 hover:bg-sunken hover:text-ink"
                    >
                      <ChevronDown className={`size-4 transition-transform ${isOpen ? "rotate-180" : ""}`} aria-hidden="true" />
                    </button>
                  </td>
                </tr>
                <tr id={`hour-${h.hour}`} hidden={!isOpen}>
                  <td colSpan={6}>{isOpen && <Details hour={h} m={m} f={f} inputCount={inputCount} />}</td>
                </tr>
              </Fragment>
            );
          })}
        </tbody>
      </table>
    </section>
  );
}
