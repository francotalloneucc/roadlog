import { formatFullDate, formatTime } from "../../lib/duty";
import type { DailyLog } from "../../types/trip";
import LogGrid from "./LogGrid";
import LogRecap from "./LogRecap";

interface Props {
  log: DailyLog;
  dayNumber: number;
  dayCount: number;
  from: string;
  to: string;
}

/** One paper log sheet: form header, the 24 h grid, remarks, and the recap. */
export default function LogSheet({ log, dayNumber, dayCount, from, to }: Props) {
  const remarks = log.entries.filter(
    (e) => e.kind !== "drive" && e.kind !== "off",
  );

  return (
    <article className="paper-sheet overflow-hidden rounded-md border border-rule">
      <header className="border-b border-rule px-4 py-3 sm:px-5">
        <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1">
          <div>
            <h3 className="font-display text-base font-bold uppercase tracking-wide text-sign-900">
              Driver&rsquo;s Daily Log
            </h3>
            <p className="text-xs text-ink-soft">
              {formatFullDate(log.date)} · sheet {dayNumber} of {dayCount}
            </p>
          </div>
          <div className="text-right">
            <div className="text-[10px] font-semibold uppercase tracking-wider text-ink-soft">
              Total miles driving today
            </div>
            <div className="font-mono text-lg font-medium text-ink">
              {Math.round(log.miles_driven)}
            </div>
          </div>
        </div>
        <div className="mt-2 flex flex-wrap gap-x-8 gap-y-1 text-sm">
          <div className="min-w-0">
            <span className="mr-2 text-[10px] font-semibold uppercase tracking-wider text-ink-soft">
              From
            </span>
            <span className="border-b border-ink-soft/40 text-ink">{from}</span>
          </div>
          <div className="min-w-0">
            <span className="mr-2 text-[10px] font-semibold uppercase tracking-wider text-ink-soft">
              To
            </span>
            <span className="border-b border-ink-soft/40 text-ink">{to}</span>
          </div>
        </div>
      </header>

      <div className="overflow-x-auto px-4 py-4 sm:px-5">
        <div className="min-w-[720px]">
          <LogGrid log={log} />
        </div>
      </div>

      {remarks.length > 0 && (
        <div className="border-t border-rule px-4 py-2.5 sm:px-5">
          <span className="text-[10px] font-semibold uppercase tracking-wider text-ink-soft">
            Remarks
          </span>
          <ul className="mt-1 flex flex-wrap gap-x-5 gap-y-1">
            {remarks.map((e, i) => (
              <li key={i} className="font-mono text-xs text-ink">
                {formatTime(e.start)} — {e.label}
              </li>
            ))}
          </ul>
        </div>
      )}

      <LogRecap log={log} />
    </article>
  );
}
