import type { DailyLog } from "../../types/trip";

/** The 70 hr / 8 day recap strip at the bottom of the paper log. */
export default function LogRecap({ log }: { log: DailyLog }) {
  const cells = [
    { key: "A", label: "On-duty hours today", value: log.recap.on_duty_hours_today },
    { key: "B", label: "Total on duty (70 h / 8 day)", value: log.recap.cycle_used_total },
    { key: "C", label: "Hours available", value: log.recap.cycle_remaining },
  ];

  return (
    <div className="border-t border-rule">
      <div className="grid grid-cols-3 divide-x divide-rule">
        {cells.map((c) => (
          <div key={c.key} className="px-4 py-2.5">
            <div className="text-[10px] font-semibold uppercase tracking-wider text-ink-soft">
              {c.key}. {c.label}
            </div>
            <div className="mt-0.5 font-mono text-base font-medium text-ink">
              {c.value.toFixed(2)}
            </div>
          </div>
        ))}
      </div>
      <p className="border-t border-rule px-4 py-1.5 text-[10px] italic text-ink-soft">
        *34 consecutive hours off duty resets the 70-hour cycle.
      </p>
    </div>
  );
}
