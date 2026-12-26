"use client";

import { Bell, BellOff } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import type { Outages } from "@/lib/api";
import { useApi } from "@/lib/hooks";
import type { Format, Messages } from "@/lib/i18n";
import {
  isOngoing,
  LARGE_CUT,
  outageRows,
  reasonOf,
  selectOutages,
  type OutageFilters, type OutageKind,
  type OutageOrder,
  type OutageRow,
} from "@/lib/outages";
import { Loading, Notice, Problem } from "./ui";

const PAGE_SIZE = 25;
const POLL_MS = 10 * 60_000;

type Props = { date: string; now: number; isToday: boolean; m: Messages; f: Format; filters: OutageFilters; onFiltersChange: (filters: OutageFilters) => void };

export default function OutagesView({ date, now, isToday, m, f, filters, onFiltersChange }: Props) {
  const state = useApi<Outages>(`/api/v1/raw-data/outages?date=${date}`, isToday ? POLL_MS : undefined);
  const { kind, province, order } = filters;
  
  
  const [page, setPage] = useState(0);

  const rows = state.data ? outageRows(state.data) : [];
  if (!state.data) {
    if (state.error) return <Problem error={state.error} m={m} onRetry={() => state.reload()} />;
    return <Loading m={m} isToday={isToday} className="h-[36rem]" />;
  }

  const provinces = [...new Set(rows.map((r) => r.province).filter(Boolean))].sort((a, b) => a.localeCompare(b, "tr"));
  const selected = selectOutages(rows, { kind, province, order });
  const pages = Math.max(1, Math.ceil(selected.length / PAGE_SIZE));
  const current = Math.min(page, pages - 1);
  const planned = rows.filter((r) => r.kind === "planned").length;
  const ongoing = isToday ? rows.filter((r) => isOngoing(r, now)).length : 0;

  return (
    <div className="grid gap-4">
      <div>
        <h1 className="text-2xl font-semibold tracking-tight">
          {m.outages.title}, {f.day(date)}
        </h1>
        <p className="mt-2 tabular-nums">
          {m.outages.count(f.integer(rows.length), f.integer(planned), f.integer(rows.length - planned))}{" "}
          {isToday && m.outages.ongoing(f.integer(ongoing))}
        </p>
        <p className="mt-1 max-w-prose text-sm text-ink-2">{m.outages.note}</p>
      </div>
      {state.error && <Notice>{m.status.refreshFailed}</Notice>}

      <div className="flex flex-wrap items-end gap-3">
        <Select
          label={m.outages.type}
          value={kind}
          onChange={(v) => { onFiltersChange({ ...filters, kind: v as OutageKind | "all" }); setPage(0); }}
          options={[["all", m.outages.all], ["planned", m.outages.planned], ["unplanned", m.outages.unplanned]]}
        />
        <Select
          label={m.outages.province}
          value={province}
          onChange={(v) => { onFiltersChange({ ...filters, province: v }); setPage(0); }}
          options={[["", m.outages.allProvinces], ...(province && !provinces.includes(province) ? [[province, province] as [string, string]] : []), ...provinces.map((p): [string, string] => [p, p])]}
        />
        <Select
          label={m.outages.sort}
          value={order}
          onChange={(v) => { onFiltersChange({ ...filters, order: v as OutageOrder }); setPage(0); }}
          options={[["subscribers", m.outages.bySubscribers], ["load", m.outages.byLoad], ["start", m.outages.byStart]]}
        />
        {isToday && <Notifications rows={rows} m={m} f={f} />}
      </div>

      {selected.length === 0 ? (
        <p className="panel p-6 text-ink-2">{m.outages.none}</p>
      ) : (
        <OutageList rows={selected.slice(current * PAGE_SIZE, (current + 1) * PAGE_SIZE)} date={date} m={m} f={f} />
      )}

      {pages > 1 && (
        <div className="flex items-center justify-between gap-4 text-sm">
          <span className="text-ink-2 tabular-nums">{m.outages.page(current + 1, pages)}</span>
          <div className="flex gap-2">
            <button type="button" className="control" disabled={current === 0} onClick={() => setPage(current - 1)}>
              {m.outages.previous}
            </button>
            <button type="button" className="control" disabled={current === pages - 1} onClick={() => setPage(current + 1)}>
              {m.outages.next}
            </button>
          </div>
        </div>
      )}
    </div>
  );
}

function OutageList({ rows, date, m, f }: { rows: OutageRow[]; date: string; m: Messages; f: Format }) {
  const time = (iso: string) => (iso.startsWith(date) ? f.clock(iso) : `${f.shortDay(iso)} ${f.clock(iso)}`);
  return (
    <div className="panel overflow-hidden">
      <table className="w-full text-sm">
        <thead className="hidden border-b border-line text-left text-ink-2 md:table-header-group">
          <tr>
            <th scope="col" className="py-2 pl-5 font-normal">{m.outages.place}</th>
            <th scope="col" className="px-3 py-2 font-normal">{m.outages.time}</th>
            <th scope="col" className="px-3 py-2 font-normal">{m.outages.reason}</th>
            <th scope="col" className="px-3 py-2 text-right font-normal">{m.outages.subscribers}</th>
            <th scope="col" className="py-2 pr-5 pl-3 text-right font-normal">{m.outages.load}</th>
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={`${r.kind}-${r.id}`} className="grid gap-x-4 gap-y-1 border-t border-line p-4 first:border-t-0 max-md:grid-cols-[1fr_auto] md:table-row md:p-0">
              <th scope="row" className="text-left align-top font-medium md:py-3 md:pl-5">
                {r.province} <span className="font-normal text-ink-2">{r.district}</span>
              </th>
              <td className="align-top whitespace-nowrap tabular-nums max-md:text-right md:px-3 md:py-3">
                {time(r.startTime)} - {time(r.endTime)}
                <span className="block text-ink-2">{m.outages[r.kind]}</span>
              </td>
              <td className="align-top text-ink-2 [overflow-wrap:anywhere] max-md:col-span-2 md:px-3 md:py-3">
                {reasonOf(r) && <span className="line-clamp-3" title={reasonOf(r)}>{reasonOf(r)}</span>}
                <span className="text-xs">{r.distributionCompanyName?.replaceAll("_", " ")}</span>
              </td>
              <td className="align-top tabular-nums md:px-3 md:py-3 md:text-right">
                {r.effectedSubscribers ? f.integer(r.effectedSubscribers) : "-"}
                <span className="text-ink-2 md:hidden"> {m.outages.subscribers.toLocaleLowerCase()}</span>
              </td>
              <td className="text-right align-top whitespace-nowrap tabular-nums md:py-3 md:pr-5 md:pl-3">
                {r.hourlyLoadAvg ? f.load(r.hourlyLoadAvg) : <span className="text-ink-3">-</span>}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

type SelectProps = { label: string; value: string; onChange: (value: string) => void; options: [string, string][] };

function Select({ label, value, onChange, options }: SelectProps) {
  return (
    <label className="grid gap-1 text-sm text-ink-2">
      {label}
      <select className="control" value={value} onChange={(e) => onChange(e.target.value)}>
        {options.map(([key, name]) => (
          <option key={key} value={key}>
            {name}
          </option>
        ))}
      </select>
    </label>
  );
}

/** Notifications start only when the reader asks for them, and only for cuts that appear after that. */
function Notifications({ rows, m, f }: { rows: OutageRow[]; m: Messages; f: Format }) {
  const [on, setOn] = useState(false);
  const [problem, setProblem] = useState<"blocked" | "unsupported" | null>(null);
  const seen = useRef<Set<number>>(new Set());

  useEffect(() => {
    if (!on) return;
    for (const row of rows) {
      if (seen.current.has(row.id) || (row.effectedSubscribers ?? 0) < LARGE_CUT) continue;
      seen.current.add(row.id);
      new Notification(m.outages.notifyTitle(`${row.province} ${row.district}`), {
        body: m.outages.notifyBody(f.integer(row.effectedSubscribers ?? 0), reasonOf(row)),
        icon: "/icon.png",
      });
    }
  }, [on, rows, m, f]);

  async function toggle() {
    if (on) return setOn(false);
    if (!("Notification" in window)) return setProblem("unsupported");
    if ((await Notification.requestPermission()) !== "granted") return setProblem("blocked");
    try {
      new Notification(m.title, { body: m.outages.notifyHelp, icon: "/icon.png" });
    } catch {
      // Android browsers have the class, but it throws when a page uses it without a service worker
      return setProblem("unsupported");
    }
    setProblem(null);
    seen.current = new Set(rows.map((r) => r.id));
    setOn(true);
  }

  return (
    <div className="flex flex-wrap items-center gap-3">
      <button type="button" className="control" aria-pressed={on} onClick={toggle}>
        {on ? <BellOff className="size-4" aria-hidden="true" /> : <Bell className="size-4" aria-hidden="true" />}
        {on ? m.outages.notifyOff : m.outages.notifyOn}
      </button>
      {(on || problem) && (
        <p className="max-w-xs text-sm text-ink-2" role="status">
          {problem === "blocked" && m.outages.notifyBlocked}
          {problem === "unsupported" && m.outages.notifyUnsupported}
          {!problem && m.outages.notifyHelp}
        </p>
      )}
    </div>
  );
}
