"use client";

import type { ReactNode } from "react";
import type { ConsumptionItem, Finance, GenerationItem, Items, LoadPlanItem, ProductionPlanItem } from "@/lib/api";
import { directionOf } from "@/lib/forecast";
import { useApi } from "@/lib/hooks";
import type { Format, Messages } from "@/lib/i18n";
import { energyRows, priceRows } from "@/lib/market";
import { hourLabel } from "@/lib/time";
import LineChart, { type Series } from "./LineChart";
import { DirectionMark, Loading, Problem } from "./ui";

type Props = { date: string; isToday: boolean; pollMs?: number; m: Messages; f: Format };

export default function MarketView({ date, isToday, pollMs, m, f }: Props) {
  const query = `?date=${date}`;
  // The first answer makes the backend fetch and store a past day. Asking for the other data sets
  // only after that keeps one visit from starting the same EPİAŞ requests several times.
  const finance = useApi<Finance>(`/api/v1/raw-data/finance${query}`, pollMs);
  const ready = isToday || finance.data !== null;
  const at = (name: string) => (ready ? `/api/v1/raw-data/${name}${query}` : null);
  const loadPlan = useApi<Items<LoadPlanItem>>(at("load_estimation"), pollMs);
  const consumption = useApi<Items<ConsumptionItem>>(at("realtime_consumption"), pollMs);
  const productionPlan = useApi<Items<ProductionPlanItem>>(at("dpp"), pollMs);
  const generation = useApi<Items<GenerationItem>>(at("realtime_generation"), pollMs);

  const energy = [loadPlan, consumption, productionPlan, generation];
  const energyError = energy.find((s) => !s.data && s.error);
  const rows = energyRows(date, loadPlan.data, consumption.data, productionPlan.data, generation.data);
  const prices = finance.data ? priceRows(date, finance.data) : [];
  const dash = <span className="text-ink-3">-</span>;
  const whole = (v: number | null) => (v === null ? dash : f.integer(v));

  return (
    <div className="grid gap-4">
      <h1 className="text-2xl font-semibold tracking-tight">{f.day(date)}</h1>
      <div className="grid items-start gap-4 lg:grid-cols-2">
        {finance.error && !finance.data ? (
          <Problem error={finance.error} m={m} onRetry={() => finance.reload()} />
        ) : finance.loading ? (
          <Loading m={m} isToday={isToday} className="h-96" />
        ) : (
          <Panel
            title={m.market.priceTitle}
            note={m.market.priceNote}
            unit={m.market.priceUnit}
            series={[
              { name: m.market.ptf, kind: "plan", values: prices.map((r) => r.ptf) },
              { name: m.market.smf, kind: "actual", values: prices.map((r) => r.smf) },
            ]}
            head={[m.market.ptf, m.market.smf, m.market.up, m.market.down, m.market.net]}
            rows={prices.map((r) => [
              r.ptf === null ? dash : f.price(r.ptf),
              r.smf === null ? dash : f.price(r.smf),
              whole(r.up),
              whole(r.down),
              r.net === null ? dash : <Net key="n" value={r.net} m={m} f={f} />,
            ])}
            m={m}
            f={f}
          />
        )}
        {energyError?.error ? (
          <Problem
            error={energyError.error}
            m={m}
            onRetry={() => energy.filter((s) => s.error).forEach((s) => s.reload())}
          />
        ) : !ready || energy.some((s) => s.loading) ? (
          finance.error ? null : <Loading m={m} isToday={isToday} className="h-96" />
        ) : (
          <Panel
            title={m.market.energyTitle}
            note={m.market.energyNote}
            unit={m.market.energyUnit}
            series={[
              { name: m.market.loadPlan, kind: "plan", values: rows.map((r) => r.loadPlan) },
              { name: m.market.consumption, kind: "actual", values: rows.map((r) => (r.partial ? null : r.consumption)) },
            ]}
            head={[m.market.loadPlan, m.market.consumption, m.market.productionPlan, m.market.generation]}
            rows={rows.map((r) => [
              whole(r.loadPlan),
              r.partial ? <Partial key="c" m={m}>{whole(r.consumption)}</Partial> : whole(r.consumption),
              whole(r.productionPlan),
              r.partial ? <Partial key="g" m={m}>{whole(r.generation)}</Partial> : whole(r.generation),
            ])}
            m={m}
            f={f}
          />
        )}
      </div>
    </div>
  );
}

/** Net instruction with the mark of its direction. */
function Net({ value, m, f }: { value: number; m: Messages; f: Format }) {
  const direction = directionOf(value);
  return (
    <span className="inline-flex items-baseline gap-1.5">
      <DirectionMark direction={direction} className="size-3 self-center" />
      <span className="sr-only">{m.direction[direction]}</span>
      {f.signed(value)}
    </span>
  );
}

function Partial({ m, children }: { m: Messages; children: ReactNode }) {
  return (
    <span className="text-ink-2">
      <span className="mr-1.5 text-xs">{m.market.partial}</span>
      {children}
    </span>
  );
}

type PanelProps = {
  title: string;
  note: string;
  unit: string;
  series: Series[];
  head: string[];
  rows: ReactNode[][];
  m: Messages;
  f: Format;
};

function Panel({ title, note, unit, series, head, rows, m, f }: PanelProps) {
  const empty = series.every((s) => s.values.every((v) => v === null));
  return (
    <section className="panel min-w-0 overflow-hidden">
      <div className="p-4 sm:p-5">
        <h2 className="font-semibold">{title}</h2>
        {empty ? (
          <p className="mt-2 text-sm text-ink-2">{m.market.empty}</p>
        ) : (
          <>
            <div className="mt-3">
              <LineChart series={series} unit={unit} f={f} label={m.table.hour} />
            </div>
            <p className="mt-3 max-w-prose text-sm text-ink-2">{note}</p>
          </>
        )}
      </div>
      {!empty && (
        <div className="overflow-x-auto border-t border-line" tabIndex={0} role="region" aria-label={title}>
          <table className="w-full text-sm">
            <thead className="border-b border-line text-ink-2">
              <tr>
                <th scope="col" className="py-2 pl-4 text-left align-bottom font-normal sm:pl-5">{m.table.hour}</th>
                {head.map((name) => (
                  <th key={name} scope="col" className="px-1.5 py-2 text-right align-bottom font-normal last:pr-4 sm:px-2 sm:last:pr-5">
                    {name}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((cells, hour) => (
                <tr key={hour} className="border-t border-line first:border-t-0">
                  <th scope="row" className="py-1.5 pl-4 text-left font-medium tabular-nums sm:pl-5">{hourLabel(hour)}</th>
                  {cells.map((cell, i) => (
                    <td key={head[i]} className="px-1.5 py-1.5 text-right whitespace-nowrap tabular-nums last:pr-4 sm:px-2 sm:last:pr-5">
                      {cell}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
