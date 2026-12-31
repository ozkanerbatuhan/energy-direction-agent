"use client";

import type { Prediction } from "@/lib/api";
import { mostlyMissing, toHour } from "@/lib/forecast";
import type { ApiState } from "@/lib/hooks";
import type { Format, Messages } from "@/lib/i18n";
import { hourKey } from "@/lib/time";
import DirectionChart from "./DirectionChart";
import HourTable from "./HourTable";
import { Glossary, ModelCard } from "./Explain";
import Summary from "./Summary";
import { Loading, Notice, Problem } from "./ui";

type Props = {
  state: ApiState<Prediction>;
  date: string;
  now: number;
  isToday: boolean;
  m: Messages;
  f: Format;
};

export default function ForecastView({ state, date, now, isToday, m, f }: Props) {
  if (!state.data) {
    if (state.error) return <Problem error={state.error} m={m} onRetry={() => state.reload()} />;
    return <Loading m={m} isToday={isToday} className="h-[36rem]" />;
  }
  const hours = state.data.hourly_predictions.map(toHour);
  const nowHour = isToday ? Number(hourKey(now).slice(11)) : null;
  const inputCount = state.data.model?.input_count ?? null;

  return (
    <div className={`grid gap-4 transition-opacity ${state.refreshing ? "opacity-60" : ""}`} aria-busy={state.refreshing}>
      {mostlyMissing(hours, inputCount) && <Notice>{m.status.mostlyMissing}</Notice>}
      <Summary hours={hours} nowHour={nowHour} date={date} m={m} f={f} />
      <DirectionChart hours={hours} nowHour={nowHour} m={m} f={f} />
      <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,2fr)_minmax(0,1fr)]">
        <HourTable hours={hours} date={date} nowHour={nowHour} m={m} f={f} inputCount={inputCount} />
        <div className="grid gap-4">
          {state.data.model && <ModelCard model={state.data.model} m={m} f={f} />}
          <Glossary m={m} />
        </div>
      </div>
    </div>
  );
}
