"use client";

import { ChevronLeft, ChevronRight } from "lucide-react";
import type { ReactNode } from "react";
import type { Messages } from "@/lib/i18n";
import { shiftDate, validDate } from "@/lib/time";

type Props = { date: string; today: string; m: Messages; onDate: (date: string) => void; children: ReactNode };

/** Date of everything below it. The children sit at the other end of the row. */
export default function Toolbar({ date, today, m, onDate, children }: Props) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-x-6 gap-y-3 py-4">
      <div className="flex items-center gap-2">
        <button
          type="button"
          className="control px-2"
          aria-label={m.toolbar.previousDay}
          onClick={() => onDate(shiftDate(date, -1))}
        >
          <ChevronLeft className="size-5" aria-hidden="true" />
        </button>
        <input
          type="date"
          className="control tabular-nums"
          aria-label={m.toolbar.date}
          value={date}
          max={today}
          onChange={(e) => {
            const picked = validDate(e.target.value, today);
            if (picked) onDate(picked);
          }}
        />
        <button
          type="button"
          className="control px-2"
          aria-label={m.toolbar.nextDay}
          disabled={date >= today}
          onClick={() => onDate(shiftDate(date, 1))}
        >
          <ChevronRight className="size-5" aria-hidden="true" />
        </button>
        {date !== today && (
          <button type="button" className="control" onClick={() => onDate(today)}>
            {m.toolbar.today}
          </button>
        )}
      </div>
      <div className="flex items-center gap-4">{children}</div>
    </div>
  );
}
